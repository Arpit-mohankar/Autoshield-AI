"""Shared state that flows through every node of the graph and is checkpointed in Postgres.

Per-turn fields (`new_image`, `quote`, `claim`) are reset by the runner on every user
message. Conversation-level fields (`image_ref`, `damage`, `payout`) persist across turns so a
claim can be completed over several messages (photo first, policy number later).
"""

from typing import Annotated, Literal, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

Intent = Literal["quote", "claims", "policy_qa"]


class AgentState(TypedDict):
    # add_messages appends (and de-duplicates by id) instead of overwriting.
    messages: Annotated[list[AnyMessage], add_messages]

    # Routing
    intent: NotRequired[Intent]
    last_agent: NotRequired[str]

    # Claims flow (persist across turns)
    image_ref: NotRequired[str | None]  # file id in the uploads volume, never base64
    damage: NotRequired[dict | None]  # vision assessment
    payout: NotRequired[dict | None]  # payout calculation for the current damage

    # Per-turn
    new_image: NotRequired[bool]
    quote: NotRequired[dict | None]  # structured quote for the UI card
    claim: NotRequired[dict | None]  # filed claim for the UI card
