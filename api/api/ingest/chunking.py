"""Text chunking using Chonkie with document title preservation."""

from __future__ import annotations

from chonkie import SentenceChunker


def chunk_document(
    title: str,
    content: str,
    target_size: int = 1500,
    overlap: int = 250,
) -> list[str]:
    """Split document content into sentence-aware chunks using Chonkie.

    Prepends document title to each chunk for context preservation.

    :param title: Document title to prepend to each chunk
    :param content: Raw document text
    :param target_size: Target character length per chunk
    :param overlap: Character overlap between consecutive chunks
    :return: List of titled text chunks
    """
    clean_content = content.strip()
    if not clean_content:
        return []

    prefix = f"Title: {title.strip()}\n\n"

    chunker = SentenceChunker(
        tokenizer="character",
        chunk_size=target_size,
        chunk_overlap=overlap,
    )
    chunks = chunker.chunk(clean_content)
    return [f"{prefix}{c.text.strip()}" for c in chunks if c.text.strip()]
