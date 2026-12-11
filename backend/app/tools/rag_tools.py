"""Policy Q&A tool: semantic search over the IRDAI / policy knowledge base in pgvector."""

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from app.rag.retriever import format_hits, retrieve
from app.workflows.context import AppContext


@tool
async def policy_kb_search(query: str, runtime: ToolRuntime[AppContext]) -> str:
    """Search the car insurance knowledge base (IRDAI rules, policy terms, add-ons,
    exclusions, claim process, AutoShield FAQ). Returns numbered passages with their
    source and section for citation, or NO_RELEVANT_DOCUMENTS.

    Args:
        query: a focused, self-contained search query, e.g. "NCB transfer to new car".
    """
    hits = await retrieve(runtime.context.pool, query)
    return format_hits(hits)


RAG_TOOLS = [policy_kb_search]
