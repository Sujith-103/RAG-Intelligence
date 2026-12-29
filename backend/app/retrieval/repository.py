"""PostgreSQL/pgvector retrieval repository enforcing permissions in SQL."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, exists, func, or_, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.document import ChunkEmbedding, Document, DocumentChunk, DocumentPermission
from app.retrieval.errors import RetrievalError, RetrievalTimeoutError
from app.schemas.retrieval import RetrievalChunkResult


def _authorized_document_clause(user_id: uuid.UUID):  # type: ignore[no-untyped-def]
    """SQL predicate limiting results to documents owned by or shared with user_id."""
    shared_exists = exists(
        select(1).where(
            DocumentPermission.document_id == Document.id,
            DocumentPermission.user_id == user_id,
        )
    )
    return or_(Document.owner_id == user_id, shared_exists)


def build_keyword_search_statement(
    *,
    query: str,
    user_id: uuid.UUID,
    kb_id: uuid.UUID | None,
    top_k: int,
    document_ids: list[uuid.UUID] | None = None,
) -> Select[tuple[
    uuid.UUID,
    uuid.UUID,
    uuid.UUID | None,
    int,
    str,
    int,
    int | None,
    str | None,
    dict[str, object],
    str | None,
    str,
    float,
]]:
    """Build parameterized PostgreSQL FTS query using GIN-indexed search_tsv.

    Uses `websearch_to_tsquery('english', :query)` for safe user query parsing
    (never throws tsquery syntax errors) and `ts_rank_cd` for relevance scoring.
    """
    ts_query = func.websearch_to_tsquery("english", query)
    rank_expr = func.ts_rank_cd(DocumentChunk.search_tsv, ts_query).label("rank")

    conditions = [
        _authorized_document_clause(user_id),
        Document.status == "indexed",
        DocumentChunk.search_tsv.op("@@")(ts_query),
    ]
    if kb_id is not None:
        conditions.append(Document.knowledge_base_id == kb_id)
    if document_ids:
        conditions.append(Document.id.in_(document_ids))

    return (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.knowledge_base_id,
            DocumentChunk.chunk_index,
            DocumentChunk.content,
            DocumentChunk.token_count,
            DocumentChunk.page_number,
            DocumentChunk.section_heading,
            DocumentChunk.metadata_json,
            Document.original_filename,
            Document.title,
            rank_expr,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(*conditions)
        .order_by(rank_expr.desc(), DocumentChunk.id.asc())
        .limit(top_k)
    )


def build_dense_search_statement(
    *,
    query_vector: list[float],
    user_id: uuid.UUID,
    kb_id: uuid.UUID | None,
    top_k: int,
    similarity_threshold: float,
    embedding_dim: int,
    embedding_model: str | None = None,
    document_ids: list[uuid.UUID] | None = None,
) -> Select[tuple[
    uuid.UUID,
    uuid.UUID,
    uuid.UUID | None,
    int,
    str,
    int,
    int | None,
    str | None,
    dict[str, object],
    str | None,
    str,
    float,
]]:
    """Build parameterized pgvector cosine-similarity SQL query (no Python vector scan).

    Cosine distance in pgvector ranges over [0, 2]; cosine similarity is (1 - distance)
    in [-1, 1]. Applying `distance <= 1 - threshold` lets PostgreSQL filter before LIMIT.
    """
    distance_expr = ChunkEmbedding.embedding.cosine_distance(query_vector).label("distance")
    max_distance = 1.0 - similarity_threshold

    conditions = [
        _authorized_document_clause(user_id),
        Document.status == "indexed",
        ChunkEmbedding.dimensions == embedding_dim,
        distance_expr <= max_distance,
    ]
    if kb_id is not None:
        conditions.append(Document.knowledge_base_id == kb_id)
    if embedding_model is not None:
        conditions.append(ChunkEmbedding.model_name == embedding_model)
    if document_ids:
        conditions.append(Document.id.in_(document_ids))

    return (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.knowledge_base_id,
            DocumentChunk.chunk_index,
            DocumentChunk.content,
            DocumentChunk.token_count,
            DocumentChunk.page_number,
            DocumentChunk.section_heading,
            DocumentChunk.metadata_json,
            Document.original_filename,
            Document.title,
            distance_expr,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
        .where(*conditions)
        .order_by(distance_expr.asc(), DocumentChunk.id.asc())
        .limit(top_k)
    )


def _apply_pg_statement_timeout(session: Session, timeout_ms: int) -> None:
    bind = session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    # Format strictly from a validated integer bound (SET LOCAL does not accept bind params).
    safe_ms = max(100, min(60_000, int(timeout_ms)))
    session.execute(text(f"SET LOCAL statement_timeout = {safe_ms}"))


class RetrievalRepository:
    """Database query repository for permission-aware chunk retrieval."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def search_dense(
        self,
        *,
        query_vector: list[float],
        user_id: uuid.UUID,
        kb_id: uuid.UUID | None,
        top_k: int,
        similarity_threshold: float,
        embedding_dim: int,
        embedding_model: str | None = None,
        document_ids: list[uuid.UUID] | None = None,
        timeout_ms: int = 5000,
    ) -> list[RetrievalChunkResult]:
        """Execute cosine-distance pgvector search strictly inside PostgreSQL."""
        stmt = build_dense_search_statement(
            query_vector=query_vector,
            user_id=user_id,
            kb_id=kb_id,
            top_k=top_k,
            similarity_threshold=similarity_threshold,
            embedding_dim=embedding_dim,
            embedding_model=embedding_model,
            document_ids=document_ids,
        )

        try:
            _apply_pg_statement_timeout(self._session, timeout_ms)
            rows = self._session.execute(stmt).all()
        except OperationalError as exc:
            err_lower = str(exc).lower()
            if "statement timeout" in err_lower or "canceling statement" in err_lower:
                raise RetrievalTimeoutError("Vector retrieval query timed out.") from exc
            raise RetrievalError("Database retrieval query failed.") from exc
        except SQLAlchemyError as exc:
            raise RetrievalError("Database retrieval query failed.") from exc

        results: list[RetrievalChunkResult] = []
        for (
            chunk_id,
            document_id,
            knowledge_base_id,
            chunk_index,
            content,
            token_count,
            page_number,
            section_heading,
            metadata_json,
            original_filename,
            title,
            distance,
        ) in rows:
            dist = round(float(distance), 6)
            similarity = round(max(-1.0, min(1.0, 1.0 - float(distance))), 6)
            results.append(
                RetrievalChunkResult(
                    chunk_id=chunk_id,
                    document_id=document_id,
                    knowledge_base_id=knowledge_base_id,
                    chunk_index=chunk_index,
                    content=content,
                    score=similarity,
                    distance=dist,
                    source_filename=original_filename or title,
                    page_number=page_number,
                    section_heading=section_heading,
                    token_count=token_count,
                    retrieval_method="dense",
                    metadata=dict(metadata_json or {}),
                )
            )
        return results

    def search_keyword(
        self,
        *,
        query: str,
        user_id: uuid.UUID,
        kb_id: uuid.UUID | None,
        top_k: int,
        document_ids: list[uuid.UUID] | None = None,
        timeout_ms: int = 5000,
    ) -> list[RetrievalChunkResult]:
        """Execute PostgreSQL full-text keyword search strictly inside the database."""
        stmt = build_keyword_search_statement(
            query=query,
            user_id=user_id,
            kb_id=kb_id,
            top_k=top_k,
            document_ids=document_ids,
        )

        try:
            _apply_pg_statement_timeout(self._session, timeout_ms)
            rows = self._session.execute(stmt).all()
        except OperationalError as exc:
            err_lower = str(exc).lower()
            if "statement timeout" in err_lower or "canceling statement" in err_lower:
                raise RetrievalTimeoutError("Keyword retrieval query timed out.") from exc
            raise RetrievalError("Database keyword retrieval query failed.") from exc
        except SQLAlchemyError as exc:
            raise RetrievalError("Database keyword retrieval query failed.") from exc

        results: list[RetrievalChunkResult] = []
        for (
            chunk_id,
            document_id,
            knowledge_base_id,
            chunk_index,
            content,
            token_count,
            page_number,
            section_heading,
            metadata_json,
            original_filename,
            title,
            rank,
        ) in rows:
            results.append(
                RetrievalChunkResult(
                    chunk_id=chunk_id,
                    document_id=document_id,
                    knowledge_base_id=knowledge_base_id,
                    chunk_index=chunk_index,
                    content=content,
                    score=round(float(rank), 6),
                    distance=None,
                    source_filename=original_filename or title,
                    page_number=page_number,
                    section_heading=section_heading,
                    token_count=token_count,
                    retrieval_method="keyword",
                    metadata=dict(metadata_json or {}),
                )
            )
        return results

    def user_can_access_knowledge_base(
        self,
        kb_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Return True if user owns the KB or holds a DocumentPermission inside it."""
        from app.models.knowledge_base import KnowledgeBase

        owns_kb = exists(
            select(1).where(KnowledgeBase.id == kb_id, KnowledgeBase.owner_id == user_id)
        )
        has_shared_doc = exists(
            select(1)
            .select_from(DocumentPermission)
            .join(Document, Document.id == DocumentPermission.document_id)
            .where(
                Document.knowledge_base_id == kb_id,
                DocumentPermission.user_id == user_id,
            )
        )
        stmt = select(or_(owns_kb, has_shared_doc))
        return bool(self._session.execute(stmt).scalar())
