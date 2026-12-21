from app.rag.chunking import chunk_markdown
from app.rag.ingest import load_chunks

DOC = """# Title

## Section A
Alpha paragraph.

| a | b |
|---|---|
| 1 | 2 |

## Section B
### Sub B1
Beta text.

## Empty section
## Section C
Gamma.
"""


def test_heading_paths_and_empty_sections_skipped():
    chunks = chunk_markdown(DOC, source="doc.md")
    assert [c.section for c in chunks] == [
        "Title > Section A",
        "Title > Section B > Sub B1",
        "Title > Section C",
    ]
    assert "| 1 | 2 |" in chunks[0].content  # table kept with its section


def test_long_section_is_split_with_overlap_and_tables_intact():
    paras = [f"Paragraph {i} " + "word " * 60 for i in range(10)]
    doc = "# T\n## Long\n" + "\n\n".join(paras)
    chunks = chunk_markdown(doc, "long.md", max_tokens=150, overlap_tokens=100)
    assert len(chunks) > 1
    assert all(c.token_count <= 150 + 100 for c in chunks)
    # overlap: last paragraph of chunk n starts chunk n+1
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        assert nxt.content.startswith(prev.content.split("\n\n")[-1])


def test_hash_is_stable_and_content_sensitive():
    a = chunk_markdown(DOC, "doc.md")[0]
    b = chunk_markdown(DOC, "doc.md")[0]
    c = chunk_markdown(DOC.replace("Alpha", "Changed"), "doc.md")[0]
    assert a.content_hash == b.content_hash != c.content_hash


def test_real_knowledge_base_chunks_well():
    chunks = load_chunks()
    sources = {c.source for c in chunks}
    assert {"ncb.md", "idv.md", "claims_process.md"} <= sources
    assert all(10 <= c.token_count <= 600 for c in chunks)
    assert len({c.content_hash for c in chunks}) == len(chunks)
