from __future__ import annotations

from api.ingest.chunking import chunk_document


def test_chunk_document_empty() -> None:
    assert chunk_document("Empty Title", "") == []
    assert chunk_document("Whitespace Title", "   \n\n   ") == []


def test_chunk_document_short_text() -> None:
    chunks = chunk_document("Client Note", "This is a short meeting note.")
    assert len(chunks) == 1
    assert chunks[0] == "Title: Client Note\n\nThis is a short meeting note."


def test_chunk_document_multiple_paragraphs() -> None:
    para1 = "Alpha " * 150  # ~900 chars
    para2 = "Beta " * 150  # ~750 chars
    para3 = "Gamma " * 150  # ~900 chars
    content = f"{para1}\n\n{para2}\n\n{para3}"

    chunks = chunk_document("Multi Para", content, target_size=1000, overlap=100)
    assert len(chunks) >= 3
    for chunk in chunks:
        assert chunk.startswith("Title: Multi Para\n\n")


def test_chunk_document_preserves_title_on_all_chunks() -> None:
    content = "Detailed sentence about portfolio diversification. " * 50
    chunks = chunk_document("Asset Allocation", content, target_size=500, overlap=50)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.startswith("Title: Asset Allocation\n\n")


def test_chunk_document_handles_financial_numbers_and_abbreviations() -> None:
    content = (
        "Client invested $1.5M in Q3. Expected annual yield is 4.85% across diversified bonds. "
        "Advisor is John Doe Jr., e.g. for wealth advisory services."
    )
    chunks = chunk_document("Portfolio Summary", content, target_size=500, overlap=50)
    assert len(chunks) == 1
    assert "$1.5M" in chunks[0]
    assert "4.85%" in chunks[0]
    assert "Jr." in chunks[0]
