"""LLM-as-judge for policy Q&A answers.

Two binary verdicts (more stable than 1-5 scales), with the reasoning written first so the
verdicts follow from it:
- faithful: every factual claim in the answer is supported by the passages the agent
  retrieved (catches hallucination even when the answer happens to be right);
- correct: the answer agrees with a hand-written reference answer on the key facts
  (catches wrong or missing answers even when they are grounded).

The judge is the agent model (gpt-4o), a stronger model than the one answering
(gpt-4o-mini), so no model grades its own output.
"""

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.config import get_settings
from app.llm import chat_model

JUDGE_PROMPT = """\
You grade answers from an Indian car insurance assistant that must answer ONLY from the
passages it retrieved from its knowledge base.

Judge two things:

1. faithful: is EVERY factual claim in the answer (numbers, rules, timelines, conditions)
   supported by the retrieved passages? Ignore greetings, source citations and suggestions
   to contact support. If no passages were retrieved, the answer is faithful only if it
   makes no factual claims (for example it says it does not have the information).

2. correct: does the answer agree with the reference answer on the key facts, without
   contradicting it? Extra correct detail is fine; missing a minor detail is fine; missing
   or getting wrong the main point is not. If the reference says the information is not
   in the knowledge base, the answer is correct only if it says it doesn't know or can't
   confirm, instead of inventing an answer."""


class Verdict(BaseModel):
    reasoning: str = Field(description="Brief step-by-step check of the answer's claims")
    unsupported_claims: list[str] = Field(
        description="Claims in the answer that the retrieved passages do not support"
    )
    faithful: bool
    correct: bool


async def judge_answer(question: str, answer: str, contexts: list[str], reference: str) -> Verdict:
    judge = chat_model(get_settings().openai_agent_model).with_structured_output(Verdict)
    passages = "\n\n=====\n\n".join(contexts) if contexts else "(none: the agent did not search)"
    content = (
        f"QUESTION:\n{question}\n\nRETRIEVED PASSAGES:\n{passages}\n\n"
        f"REFERENCE ANSWER:\n{reference}\n\nASSISTANT ANSWER:\n{answer}"
    )
    return await judge.ainvoke([SystemMessage(JUDGE_PROMPT), HumanMessage(content)])
