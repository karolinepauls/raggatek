"""Document ingestion workflow: chunking, embedding, vector storage, and summarisation via DBOS."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import logstruct
from dbos import DBOS, WorkflowHandle
from dbos._enqueue_options import EnqueueOptions
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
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
from api.models import Document, DocumentState
from api.workflows.dbos_app import DOCUMENT_QUEUE, get_dbos_client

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


@DBOS.step()
async def step_mark_processing(document_pub_id: str) -> dict[str, str] | None:
    """Step 1: Set document state to 'processing' and fetch metadata."""
    try:
        doc_uuid = UUID(document_pub_id)
    except ValueError:
        log.warning("Invalid UUID for document ingestion", public_id=document_pub_id)
        return None

    async with db.Session() as session:
        try:
            result = await session.execute(
                select(Document).where(Document.pub_id == doc_uuid).options(joinedload(Document.client))
            )
            document = result.scalar_one_or_none()
            if document is None:
                log.warning("Document not found for ingestion", public_id=document_pub_id)
                return None

            document.state = DocumentState.PROCESSING
            await session.commit()
            return {
                "title": document.title,
                "content": document.content,
                "client_pub_id": str(document.client.pub_id),
            }
        except StaleDataError:
            log.info("Document deleted during processing step", public_id=document_pub_id)
            return None


@DBOS.step()
async def step_chunk_and_embed(title: str, content: str) -> tuple[list[str], list[list[float]]]:
    """Step 2: Split text into chunks and call OpenRouter embeddings."""
    chunks = chunk_document(title=title, content=content)
    vectors = await create_embeddings(chunks)
    return chunks, vectors


@DBOS.step()
async def step_upsert_qdrant(
    document_pub_id: str,
    client_pub_id: str,
    title: str,
    chunks: list[str],
    vectors: list[list[float]],
) -> None:
    """Step 3: Persist chunk embeddings into Qdrant."""
    doc_uuid = UUID(document_pub_id)
    client_uuid = UUID(client_pub_id)
    await ensure_collection()
    await delete_document_points(doc_uuid)
    await upsert_document_chunks(
        document_id=doc_uuid,
        client_id=client_uuid,
        title=title,
        chunks=chunks,
        vectors=vectors,
    )


@DBOS.step()
async def step_summarise(
    content: str,
    primary_model: str = config.OPENROUTER_SUMMARY_MODEL,
    fallback_model: str = config.OPENROUTER_SUMMARY_FALLBACK_MODEL,
) -> str | None:
    """Step 4: Generate optional 2-3 sentence document summary with fallback."""
    clean_text = content.strip()
    if not clean_text:
        return None

    messages = [
        {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
        {"role": "user", "content": clean_text},
    ]

    # Primary attempt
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


@DBOS.step()
async def step_record_embedding_failure(document_pub_id: str, error_message: str) -> None:
    """Record an embedding failure and update state to 'failed' if attempts exhausted."""
    async with db.Session() as session:
        try:
            result = await session.execute(select(Document).where(Document.pub_id == document_pub_id))
            document = result.scalar_one_or_none()
            if document is None:
                return
            document.embedding_failure_count += 1
            if document.embedding_failure_count >= MAX_EMBEDDING_FAILURES:
                document.state = DocumentState.FAILED
            else:
                document.state = DocumentState.PENDING
            await session.commit()
            log.error(
                "Embedding failure recorded",
                public_id=document_pub_id,
                count=document.embedding_failure_count,
                error=error_message,
            )
        except StaleDataError:
            log.info("Document deleted while recording failure", public_id=document_pub_id)


@DBOS.step()
async def step_finalise(document_pub_id: str, summary: str | None) -> None:
    """Step 5: Record summary and transition document state to 'ready'."""
    async with db.Session() as session:
        try:
            result = await session.execute(select(Document).where(Document.pub_id == document_pub_id))
            document = result.scalar_one_or_none()
            if document is None:
                return
            if summary is None:
                document.summary_failure_count += 1
                document.summary = None
            else:
                document.summary = summary
            document.state = DocumentState.READY
            await session.commit()
            log.info("Document ingestion finalized to ready", public_id=document_pub_id)
        except StaleDataError:
            log.info("Document deleted while finalizing state", public_id=document_pub_id)


@DBOS.workflow()
async def process_document_workflow(document_pub_id: str) -> bool:
    """Durable DBOS workflow orchestrating document ingestion."""
    meta = await step_mark_processing(document_pub_id)
    if meta is None:
        return False

    # Request an embedding
    try:
        chunks, vectors = await step_chunk_and_embed(title=meta["title"], content=meta["content"])
    except (OpenRouterAPIError, Exception) as exc:
        await step_record_embedding_failure(document_pub_id, str(exc))
        return False

    # Start Qdrant indexing
    try:
        await step_upsert_qdrant(
            document_pub_id=document_pub_id,
            client_pub_id=meta["client_pub_id"],
            title=meta["title"],
            chunks=chunks,
            vectors=vectors,
        )
    except (QdrantError, Exception) as exc:
        await step_record_embedding_failure(document_pub_id, str(exc))
        return False

    # Create a summary (non-critical path)
    summary = await step_summarise(content=meta["content"])

    # Write data to the DB.
    await step_finalise(document_pub_id, summary)
    return True


async def enqueue_document_ingestion_in_transaction(
    session: AsyncSession,
    document_pub_id: UUID,
) -> str:
    """Enqueue process_document_workflow within the active SQLAlchemy transaction."""
    conn = await session.connection()
    client = get_dbos_client()
    options: EnqueueOptions = {
        "queue_name": DOCUMENT_QUEUE,
        "workflow_name": "process_document_workflow",
    }
    doc_id_str = str(document_pub_id)
    handle: WorkflowHandle[Any] = await conn.run_sync(
        lambda sync_conn: client.enqueue_in_transaction(sync_conn, options, doc_id_str)
    )
    return handle.workflow_id


async def ingest_document(document_id: UUID, wait: bool = False) -> bool:
    """Explicitly execute the document ingestion workflow."""
    return await process_document_workflow(str(document_id))


async def create_summary(
    text: str,
    primary_model: str = config.OPENROUTER_SUMMARY_MODEL,
    fallback_model: str = config.OPENROUTER_SUMMARY_FALLBACK_MODEL,
) -> str | None:
    """Direct helper to generate a summary without running full document workflow."""
    return await step_summarise(content=text, primary_model=primary_model, fallback_model=fallback_model)
