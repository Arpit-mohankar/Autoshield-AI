"""HTTP API tests: real FastAPI app + middleware + error handlers, fake LLMs, in-memory
checkpointer, no database. Covers validation, uploads, rate limiting and error mapping."""

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from app.api import routes
from app.api.ratelimit import limiter
from app.config import get_settings
from app.main import create_app
from tests.fakes import FakeRouter, ScriptedChatModel, build_fake_graph, tool_call

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
GIF = b"GIF89a" + b"\x00" * 200


@pytest.fixture
def make_client(monkeypatch, tmp_path):
    """Build an API client around a fake graph. Env overrides apply to Settings."""
    clients = []

    def _make(router: FakeRouter, agent: ScriptedChatModel, **env):
        env = {"UPLOAD_DIR": str(tmp_path), "RATE_LIMIT": "100/minute", **env}
        for k, v in env.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
        limiter.reset()

        app = create_app(with_lifespan=False)
        graph = build_fake_graph(monkeypatch, router, agent)
        app.state.graph, app.state.checkpointer, app.state.pool = graph, graph.checkpointer, None
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        client = httpx.AsyncClient(transport=transport, base_url="http://test")
        clients.append(client)
        return client, graph

    yield _make
    get_settings.cache_clear()


def quote_script() -> ScriptedChatModel:
    return ScriptedChatModel(
        responses=[
            tool_call("calculate_premium", {"vehicle_name": "Swift", "age_years": 2}, "c1"),
            AIMessage(content="Three plans for your Swift."),
        ]
    )


async def test_chat_happy_path_and_thread_continuity(make_client):
    agent = quote_script()
    agent.responses.append(AIMessage(content="Glad to help!"))
    client, _ = make_client(FakeRouter(["quote", "policy_qa"]), agent)

    r = await client.post("/api/chat", data={"message": "Quote for 2 year old Swift"})
    assert r.status_code == 200
    body = r.json()
    assert body["agent"] == "quote_agent" and body["tools_used"] == ["calculate_premium"]
    assert body["reply"] == "Three plans for your Swift."
    assert {p["name"] for p in body["quote"]["plans"]} >= {"Comprehensive"}
    assert r.headers["X-Request-ID"] == body["request_id"]

    r2 = await client.post("/api/chat", data={"message": "thanks", "thread_id": body["thread_id"]})
    assert r2.status_code == 200 and r2.json()["thread_id"] == body["thread_id"]
    assert r2.json()["quote"] is None


@pytest.mark.parametrize(
    ("data", "code"),
    [
        ({"message": "   "}, "empty_message"),
        ({"message": "x" * 2001}, "message_too_long"),
        ({"message": "hi", "thread_id": "../../etc"}, "invalid_thread_id"),
    ],
)
async def test_input_validation(make_client, data, code):
    client, _ = make_client(FakeRouter(), ScriptedChatModel())
    r = await client.post("/api/chat", data=data)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == code
    assert r.json()["error"]["request_id"]


async def test_image_upload_routes_to_claims(make_client, tmp_path):
    router = FakeRouter()
    agent = ScriptedChatModel(responses=[AIMessage(content="Please share your policy number.")])
    client, _ = make_client(router, agent)

    r = await client.post("/api/chat", files={"image": ("dent.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 200
    assert r.json()["agent"] == "claims_agent" and router.calls == 0
    assert len(list(tmp_path.glob("*.jpg"))) == 1


async def test_rejects_non_image_even_with_image_content_type(make_client):
    client, _ = make_client(FakeRouter(), ScriptedChatModel())
    r = await client.post("/api/chat", files={"image": ("x.jpg", GIF, "image/jpeg")})
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_image"


async def test_rejects_oversized_image(make_client):
    client, _ = make_client(FakeRouter(), ScriptedChatModel(), MAX_IMAGE_MB=1)
    big = JPEG + b"\x00" * (2**20)
    r = await client.post("/api/chat", files={"image": ("big.jpg", big, "image/jpeg")})
    assert r.status_code == 413 and r.json()["error"]["code"] == "image_too_large"


async def test_rate_limit(make_client):
    agent = ScriptedChatModel(responses=[AIMessage(content="ok"), AIMessage(content="ok")])
    client, _ = make_client(FakeRouter(["policy_qa"] * 2), agent, RATE_LIMIT="2/minute")
    for _ in range(2):
        assert (await client.post("/api/chat", data={"message": "hi"})).status_code == 200
    r = await client.post("/api/chat", data={"message": "hi"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "rate_limited" and r.headers["Retry-After"] == "60"


async def test_openai_auth_failure_is_a_friendly_503(make_client):
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    error = openai.AuthenticationError(
        "Incorrect API key sk-***", response=httpx.Response(401, request=request), body=None
    )
    client, _ = make_client(FakeRouter(["policy_qa"]), ScriptedChatModel(responses=[error]))
    r = await client.post("/api/chat", data={"message": "hi"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "ai_unavailable"
    assert "sk-" not in r.text  # provider details are logged, not returned


async def test_slow_turn_times_out_with_504(make_client):
    agent = ScriptedChatModel(responses=[AIMessage(content="late")], delay_seconds=2)
    client, _ = make_client(FakeRouter(["policy_qa"]), agent, REQUEST_TIMEOUT_SECONDS=0.2)
    r = await client.post("/api/chat", data={"message": "hi"})
    assert r.status_code == 504 and r.json()["error"]["code"] == "timeout"


async def test_unexpected_error_hides_details(make_client):
    agent = ScriptedChatModel(responses=[RuntimeError("db password is hunter2")])
    client, _ = make_client(FakeRouter(["policy_qa"]), agent)
    r = await client.post("/api/chat", data={"message": "hi"})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error" and "hunter2" not in r.text


async def test_reset_clears_conversation(make_client):
    client, graph = make_client(FakeRouter(["quote"]), quote_script())
    thread = (await client.post("/api/chat", data={"message": "quote"})).json()["thread_id"]
    config = {"configurable": {"thread_id": thread}}
    assert (await graph.aget_state(config)).values

    r = await client.post("/api/reset", json={"thread_id": thread})
    assert r.status_code == 200
    assert r.json()["cleared_thread_id"] == thread and r.json()["thread_id"] != thread
    assert not (await graph.aget_state(config)).values


async def test_health(make_client, monkeypatch):
    monkeypatch.delenv("GIT_SHA", raising=False)
    client, _ = make_client(FakeRouter(), ScriptedChatModel())
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.json()["commit"] == "dev"  # CI images set GIT_SHA


async def test_health_reports_commit(make_client, monkeypatch):
    monkeypatch.setenv("GIT_SHA", "abc1234")
    client, _ = make_client(FakeRouter(), ScriptedChatModel())
    r = await client.get("/health")
    assert r.json()["commit"] == "abc1234"


class FakeLangSmith:
    def __init__(self, error: Exception | None = None):
        self.error, self.feedback = error, []

    def create_feedback(self, run_id, **kwargs):
        if self.error:
            raise self.error
        self.feedback.append({"run_id": str(run_id), **kwargs})


@pytest.fixture
def feedback_client(make_client, monkeypatch):
    def _make(enabled: bool = True, error: Exception | None = None):
        fake = FakeLangSmith(error)
        monkeypatch.setattr(routes, "tracing_is_enabled", lambda: enabled)
        monkeypatch.setattr(routes, "langsmith_client", lambda: fake)
        client, _ = make_client(FakeRouter(), ScriptedChatModel())
        return client, fake

    return _make


RUN_ID = "0b8f3c2e-6d1a-4c5e-9f7a-2b3c4d5e6f70"


async def test_feedback_is_recorded_in_langsmith(feedback_client):
    client, fake = feedback_client()
    r = await client.post(
        "/api/feedback", json={"run_id": RUN_ID, "score": 1, "comment": "Clear answer"}
    )
    assert r.status_code == 204
    assert fake.feedback == [
        {"run_id": RUN_ID, "key": "user_score", "score": 1, "comment": "Clear answer"}
    ]


@pytest.mark.parametrize(
    "body",
    [{"run_id": "not-a-uuid", "score": 1}, {"run_id": RUN_ID, "score": 5}, {"score": 0}],
)
async def test_feedback_validation(feedback_client, body):
    client, fake = feedback_client()
    r = await client.post("/api/feedback", json=body)
    assert r.status_code == 422 and fake.feedback == []


async def test_feedback_when_tracing_is_off(feedback_client):
    client, _ = feedback_client(enabled=False)
    r = await client.post("/api/feedback", json={"run_id": RUN_ID, "score": 0})
    assert r.status_code == 503 and r.json()["error"]["code"] == "feedback_unavailable"


async def test_feedback_langsmith_failure_is_a_502(feedback_client):
    client, _ = feedback_client(error=ConnectionError("down"))
    r = await client.post("/api/feedback", json={"run_id": RUN_ID, "score": 0})
    assert r.status_code == 502 and r.json()["error"]["code"] == "feedback_failed"
