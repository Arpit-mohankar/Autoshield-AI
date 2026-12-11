"""Export the LangGraph workflow as a Mermaid diagram (rendered by GitHub in markdown).

python -m scripts.draw_graph > ../docs/graph.md
"""

from app.workflows.graph import build_graph

if __name__ == "__main__":
    mermaid = build_graph().get_graph().draw_mermaid()
    print("# AutoShield AI: LangGraph workflow\n\n```mermaid\n" + mermaid + "```")
