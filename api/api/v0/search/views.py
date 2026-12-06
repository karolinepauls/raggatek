from __future__ import annotations

import asyncio
from typing import Annotated
from uuid import UUID

import logstruct
from async_lru import alru_cache
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import joinedload

from api import db
from api.clients.openrouter import OpenRouterAPIError, create_embeddings
from api.clients.qdrant import QdrantError, search_document_chunks
from api.models import Client, Document, DocumentState
from api.v0.search.schemas import ClientSearchResult, DocumentSearchResult, SearchResult

log = logstruct.getLogger(__name__)

router = APIRouter(tags=["search"])


STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "in",
    "on",
    "at",
    "to",
    "for",
    "of",
    "with",
    "by",
    "from",
    "as",
    "is",
    "was",
    "are",
    "were",
    "be",
    "been",
    "that",
    "this",
}


def calculate_client_score(client: Client, q_lower: str, db_similarity: float = 0.0) -> float:
    """Calculate calibrated match score for client in [0.0, 1.0].

    :param client: Client database model instance
    :param q_lower: Lowercase search query string
    :param db_similarity: Trigram word similarity computed in PostgreSQL
    :return: Match score float between 0.0 and 1.0
    """
    email_lower = client.email.lower()
    first_lower = client.first_name.lower()
    last_lower = client.last_name.lower()
    full_name_lower = f"{first_lower} {last_lower}"
    desc_lower = (client.description or "").lower()

    if q_lower in (email_lower, first_lower, last_lower, full_name_lower):
        return 1.0

    if q_lower in email_lower:
        ratio = len(q_lower) / len(email_lower)
        return float(round(0.85 + 0.10 * ratio, 4))

    if q_lower in full_name_lower or q_lower in first_lower or q_lower in last_lower:
        ratio = len(q_lower) / len(full_name_lower)
        return float(round(0.85 + 0.10 * ratio, 4))

    if q_lower in desc_lower:
        return 0.75

    # Check meaningful word-level overlap in description or names (excluding stopwords)
    sig_words = [w for w in q_lower.split() if len(w) > 2 and w not in STOPWORDS]
    if sig_words:
        desc_matches = sum(1 for w in sig_words if w in desc_lower)
        name_matches = sum(1 for w in sig_words if w in full_name_lower or w in email_lower)
        if name_matches == len(sig_words):
            return 0.85
        if desc_matches == len(sig_words):
            return 0.70
        if desc_matches >= 2 and (desc_matches / len(sig_words)) >= 0.5:
            return float(round(0.40 + 0.20 * (desc_matches / len(sig_words)), 4))

    # Trigram similarity fallback for typos and fuzzy matches
    if db_similarity >= 0.50:
        return float(round(0.50 + 0.35 * db_similarity, 4))

    return 0.20


async def search_clients(q: str, limit: int) -> list[ClientSearchResult]:
    """Search clients by email, name, or description in PostgreSQL using trigram GIN indexes.

    :param q: Sanitised query string
    :param limit: Result limit
    :return: List of ClientSearchResult items
    """
    q_trimmed = q.strip()
    if not q_trimmed:
        return []

    q_lower = q_trimmed.lower()
    pattern = f"%{q_trimmed}%"
    sig_words = [w.strip() for w in q_trimmed.split() if len(w.strip()) > 2 and w.lower() not in STOPWORDS]

    q_lit = literal(q_trimmed)
    conditions = [
        Client.email.ilike(pattern),
        Client.first_name.ilike(pattern),
        Client.last_name.ilike(pattern),
        (Client.first_name + " " + Client.last_name).ilike(pattern),
        Client.description.ilike(pattern),
        q_lit.op("<%")(Client.email),
        q_lit.op("<%")(Client.first_name),
        q_lit.op("<%")(Client.last_name),
        q_lit.op("<%")(Client.description),
    ]
    for w in sig_words:
        w_lit = literal(w)
        w_pat = f"%{w}%"
        conditions.extend(
            [
                Client.email.ilike(w_pat),
                Client.first_name.ilike(w_pat),
                Client.last_name.ilike(w_pat),
                Client.description.ilike(w_pat),
                w_lit.op("<%")(Client.description),
            ]
        )

    sim_score = func.greatest(
        func.word_similarity(q_lit, Client.email),
        func.word_similarity(q_lit, Client.first_name),
        func.word_similarity(q_lit, Client.last_name),
        func.word_similarity(q_lit, func.coalesce(Client.description, "")),
    ).label("similarity")

    async with db.Session() as session:
        query = select(Client, sim_score).where(or_(*conditions)).order_by(sim_score.desc()).limit(limit * 2)
        result = await session.execute(query)
        rows = result.all()

    scored_clients: list[ClientSearchResult] = []
    for client, sim in rows:
        sim_val = float(sim) if sim is not None else 0.0
        score = calculate_client_score(client, q_lower, db_similarity=sim_val)
        if score < 0.30:
            continue
        item = ClientSearchResult.model_validate(client)
        item.score = score
        scored_clients.append(item)

    scored_clients.sort(key=lambda x: x.score, reverse=True)
    return scored_clients[:limit]


@alru_cache(maxsize=1024)
async def get_query_embedding(query: str) -> list[float]:
    """Generate dense embedding for search query with in-process LRU cache.

    :param query: Lowercase query string to embed
    :return: 1024-dimensional float vector
    """
    vectors = await create_embeddings([query])
    return vectors[0]


def calibrate_vector_score(raw_score: float) -> float:
    """Calibrate raw cosine similarity to [0.0, 1.0] matching client score scales.

    Perplexity embeddings typically yield raw cosine similarities between 0.12 (noise)
    and 0.52 (near-exact semantic match). We map:
      <= 0.12  -> 0.00 (noise floor)
      0.20     -> ~0.35 (moderate semantic match)
      0.35     -> ~0.70 (strong semantic match)
      0.45     -> ~0.88 (very strong semantic match)
      >= 0.52  -> 1.00 (near-exact match)
    """
    if raw_score <= 0.12:
        return 0.0
    normalized = (raw_score - 0.12) / (0.52 - 0.12)
    scaled = min(1.0, max(0.0, normalized)) ** 0.8
    return float(round(scaled, 4))


def clean_snippet(chunk_text: str, max_chars: int = 350) -> str:
    """Format and clean chunk snippet for response."""
    text = chunk_text
    if text.startswith("Title:"):
        parts = text.split("\n\n", 1)
        if len(parts) > 1:
            text = parts[1]
    text = " ".join(text.split())
    if len(text) > max_chars:
        cutoff = text[:max_chars].rfind(" ")
        text = text[:cutoff] + "..." if cutoff > max_chars // 2 else text[:max_chars] + "..."
    return text


async def search_documents(q: str, limit: int) -> list[DocumentSearchResult]:
    """Search documents by semantic content in Qdrant and hydrate from PostgreSQL.

    :param q: Sanitised query string
    :param limit: Result limit
    :return: List of DocumentSearchResult items
    """
    q_trimmed = q.strip()
    if not q_trimmed:
        return []

    vector = await get_query_embedding(q_trimmed.lower())
    points = await search_document_chunks(vector=vector, limit=max(limit * 5, 50))

    best_matches: dict[UUID, tuple[float, str]] = {}
    for point in points:
        payload = point.get("payload", {})
        doc_id_str = payload.get("document_id")
        if not doc_id_str:
            continue
        try:
            doc_uuid = UUID(doc_id_str)
        except ValueError:
            continue
        score = float(point.get("score", 0.0))
        chunk_text = str(payload.get("chunk_text", ""))
        if doc_uuid not in best_matches or score > best_matches[doc_uuid][0]:
            best_matches[doc_uuid] = (score, chunk_text)

    if not best_matches:
        return []

    async with db.Session() as session:
        result = await session.execute(
            select(Document)
            .where(Document.pub_id.in_(best_matches.keys()))
            .where(Document.state == DocumentState.READY)
            .options(joinedload(Document.client))
        )
        documents = result.scalars().all()

    doc_results: list[DocumentSearchResult] = []
    for doc in documents:
        raw_score, raw_snippet = best_matches[doc.pub_id]
        calibrated_score = calibrate_vector_score(raw_score)
        if calibrated_score <= 0.0:
            continue
        item = DocumentSearchResult.model_validate(doc)
        item.score = calibrated_score
        item.snippet = clean_snippet(raw_snippet)
        doc_results.append(item)

    doc_results.sort(key=lambda x: x.score, reverse=True)
    return doc_results[:limit]


@router.get(
    "/search",
    response_model=list[SearchResult],
    summary="Omni-search across clients and documents",
)
async def search(
    q: Annotated[str, Query(min_length=1, description="Search query string")],
    limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return")] = 20,
) -> list[SearchResult]:
    """Omni-search matching clients by email/name/description and documents by semantic content."""
    q_trimmed = q.strip()
    if not q_trimmed:
        return []

    try:
        async with asyncio.TaskGroup() as tg:
            client_task = tg.create_task(search_clients(q_trimmed, limit))
            doc_task = tg.create_task(search_documents(q_trimmed, limit))
        clients = client_task.result()
        docs = doc_task.result()
    except* (OpenRouterAPIError, QdrantError) as exc_group:
        log.error("Search upstream dependency failure", error=str(exc_group.exceptions))
        raise HTTPException(
            status_code=status.HTTP_424_FAILED_DEPENDENCY,
            detail="Search upstream dependency unavailable",
        )

    results: list[ClientSearchResult | DocumentSearchResult] = [*clients, *docs]
    results.sort(key=lambda x: x.score, reverse=True)
    return results[:limit]
