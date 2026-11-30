"""Document ingestion workflow: chunking, embedding, vector storage, and summarisation."""

from __future__ import annotations

from uuid import UUID

import logstruct
from sqlalchemy import select
from sqlalchemy.orm import joinedload
from sqlalchemy.orm.exc import StaleDataError

from api import config, db
from api.clients.openrouter import (
    OpenRouterAPIError,
    OpenRouterRateLimitError,
    create_chat_completion,
    create_embeddings,
)
from api.clients.qdrant import (
    QdrantError,
    delete_document_points,
    ensure_collection,
    upsert_document_chunks,
)
from api.ingest.chunking import chunk_document
from api.models import Document

log = logstruct.getLogger(__name__)

MAX_EMBEDDING_FAILURES = 3
MAX_SUMMARY_LENGTH = 1000

SUMMARY_SYSTEM_PROMPT = (
    "You are a helpful assistant for wealth advisors. "
    "Provide a concise 2-3 sentence summary capturing the key information of the document "
    f"(under {MAX_SUMMARY_LENGTH} characters)."
)


def _validate_and_format_summary(summary: str) -> str:
    cleaned = summary.strip()
    if len(cleaned) > MAX_SUMMARY_LENGTH:
        return cleaned[:MAX_SUMMARY_LENGTH].rstrip()
    return cleaned


async def create_summary(
    text: str,
    primary_model: str = config.OPENROUTER_SUMMARY_MODEL,
    fallback_model: str = config.OPENROUTER_SUMMARY_FALLBACK_MODEL,
) -> str | None:
    """Generate a concise summary using the primary model with fallback on rate limits or errors.

    Validates that the returned summary does not exceed MAX_SUMMARY_LENGTH characters.
    Catches failures non-critically, returning None on failure.
    """
    clean_text = text.strip()
    if not clean_text:
        return None

    messages = [
        {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
        {"role": "user", "content": clean_text},
    ]

    # Primary attempt (typically free tier)
    try:
        raw_summary = await create_chat_completion(messages=messages, model=primary_model)
        return _validate_and_format_summary(raw_summary)
    except OpenRouterRateLimitError as exc:
        log.warning(
            "Primary summary model hit rate limit, attempting fallback model",
            primary_model=primary_model,
            fallback_model=fallback_model,
            error=str(exc),
        )
    except OpenRouterAPIError as exc:
        log.warning(
            "Primary summary model failed, attempting fallback model",
            primary_model=primary_model,
            fallback_model=fallback_model,
            error=str(exc),
        )

    # Fallback attempt
    try:
        raw_summary = await create_chat_completion(messages=messages, model=fallback_model)
        log.info("Summary generated successfully using fallback model", fallback_model=fallback_model)
        return _validate_and_format_summary(raw_summary)
    except (OpenRouterRateLimitError, OpenRouterAPIError) as exc:
        log.warning(
            "Fallback summary model also failed, skipping summary",
            fallback_model=fallback_model,
            error=str(exc),
        )
        return None


async def ingest_document(document_id: UUID) -> None:
    """Execute the end-to-end ingestion pipeline for a document.

    Divides the procedure into clear steps:
    1. Mark document as 'processing'
    2. Split content into titled chunks and generate embeddings
    3. Persist vectors in Qdrant (overwriting previous chunks)
    4. Generate optional summary via OpenRouter
    5. Finalise document state to 'ready' (or 'failed' on embedding failure)
    """
    log.info("Starting document ingestion workflow", public_id=str(document_id))

    async with db.Session() as session:
        try:
            # Load document with eager-loaded client relation
            result = await session.execute(
                select(Document).where(Document.pub_id == document_id).options(joinedload(Document.client))
            )
            document = result.scalar_one_or_none()
            if document is None:
                log.warning("Document not found for ingestion", public_id=str(document_id))
                return

            document.state = "processing"
            await session.commit()

            # Step 1: Chunking & Embeddings
            chunks = chunk_document(title=document.title, content=document.content)
            vectors: list[list[float]] = []
            try:
                vectors = await create_embeddings(chunks)
            except OpenRouterAPIError as exc:
                log.error("Embedding generation failed", public_id=str(document_id), error=str(exc))
                document.embedding_failure_count += 1
                if document.embedding_failure_count >= MAX_EMBEDDING_FAILURES:
                    document.state = "failed"
                else:
                    document.state = "pending"
                await session.commit()
                return

            # Step 2: Qdrant Indexing
            try:
                await ensure_collection()
                # Clean up any previous vectors for this document
                await delete_document_points(document.pub_id)
                await upsert_document_chunks(
                    document_id=document.pub_id,
                    client_id=document.client.pub_id,
                    title=document.title,
                    chunks=chunks,
                    vectors=vectors,
                )
            except QdrantError as exc:
                log.error("Qdrant indexing failed", public_id=str(document_id), error=str(exc))
                document.embedding_failure_count += 1
                if document.embedding_failure_count >= MAX_EMBEDDING_FAILURES:
                    document.state = "failed"
                else:
                    document.state = "pending"
                await session.commit()
                return

            # Step 3: Optional Document Summary (non-critical)
            summary = await create_summary(document.content)
            if summary is None:
                document.summary_failure_count += 1
                document.summary = None
                log.warning("Summary generation produced no result", public_id=str(document_id))
            else:
                document.summary = summary
                log.info("Generated document summary", public_id=str(document_id))

            # Step 4: Finalise Status
            document.state = "ready"
            await session.commit()
            log.info("Document ingestion completed successfully", public_id=str(document_id))
        except StaleDataError:
            log.info("Document deleted during ingestion, aborting workflow", public_id=str(document_id))
            return
