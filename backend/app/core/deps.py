"""FastAPI dependency providers."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import TokenPayload, decode_token
from app.db.session import session_generator
from app.ingestion.storage import LocalFileStorage
from app.models.user import User
from app.providers.embedding import EmbeddingProvider
from app.providers.llm import LLMProvider
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.evaluation_repo import EvaluationDatasetRepository
from app.repositories.knowledge_base_repo import KnowledgeBaseRepository
from app.repositories.user_repo import UserRepository
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.services.auth_service import AuthService
from app.services.conversation_service import ConversationService
from app.services.document_service import DocumentService
from app.services.evaluation_dataset_service import EvaluationDatasetService
from app.services.evaluation_runner_service import EvaluationExecutionService, EvaluationRunner
from app.services.ingestion_service import IngestionRunner, IngestionService
from app.services.knowledge_base_service import KnowledgeBaseService
from app.services.memory_service import ConversationMemoryService
from app.services.rag_service import RAGOrchestrationService
from app.services.retrieval_service import UnifiedRetrievalService

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Generator[Session, None, None]:
    yield from session_generator(request.app.state.session_factory)


def get_user_repository(session: Annotated[Session, Depends(get_db)]) -> UserRepository:
    return UserRepository(session)


def get_auth_service(
    repo: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthService:
    return AuthService(repo, settings)


def get_knowledge_base_repository(
    session: Annotated[Session, Depends(get_db)],
) -> KnowledgeBaseRepository:
    return KnowledgeBaseRepository(session)


def get_file_storage(request: Request) -> LocalFileStorage:
    return request.app.state.file_storage


def get_embedding_provider(request: Request) -> EmbeddingProvider:
    return request.app.state.embedding_provider


def get_llm_provider(request: Request) -> LLMProvider:
    return request.app.state.llm_provider


def get_ingestion_service(request: Request) -> IngestionService:
    return request.app.state.ingestion_service


def get_ingestion_runner(request: Request) -> IngestionRunner:
    return request.app.state.ingestion_runner


def get_document_repository(
    session: Annotated[Session, Depends(get_db)],
) -> DocumentRepository:
    return DocumentRepository(session)


def get_document_service(
    doc_repo: Annotated[DocumentRepository, Depends(get_document_repository)],
    kb_repo: Annotated[KnowledgeBaseRepository, Depends(get_knowledge_base_repository)],
    storage: Annotated[LocalFileStorage, Depends(get_file_storage)],
    runner: Annotated[IngestionRunner, Depends(get_ingestion_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DocumentService:
    return DocumentService(
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        storage=storage,
        runner=runner,
        settings=settings,
    )


def get_knowledge_base_service(
    repo: Annotated[KnowledgeBaseRepository, Depends(get_knowledge_base_repository)],
    storage: Annotated[LocalFileStorage, Depends(get_file_storage)],
) -> KnowledgeBaseService:
    return KnowledgeBaseService(repo, file_cleanup_callback=storage.delete_kb_files)


def get_retrieval_repository(
    session: Annotated[Session, Depends(get_db)],
) -> RetrievalRepository:
    return RetrievalRepository(session)


def get_query_embedding_service(
    provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> QueryEmbeddingService:
    return QueryEmbeddingService(
        provider,
        expected_dim=settings.embedding_dim,
        max_query_chars=settings.retrieval_max_query_chars,
    )


def get_retrieval_service(
    repo: Annotated[RetrievalRepository, Depends(get_retrieval_repository)],
    query_embedder: Annotated[QueryEmbeddingService, Depends(get_query_embedding_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> UnifiedRetrievalService:
    return UnifiedRetrievalService(
        retrieval_repo=repo,
        query_embedding_service=query_embedder,
        settings=settings,
    )


def get_rag_service(
    retrieval_service: Annotated[UnifiedRetrievalService, Depends(get_retrieval_service)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RAGOrchestrationService:
    return RAGOrchestrationService(
        retrieval_service=retrieval_service,
        llm_provider=llm_provider,
        settings=settings,
    )


def get_conversation_repository(
    session: Annotated[Session, Depends(get_db)],
) -> ConversationRepository:
    return ConversationRepository(session)


def get_memory_service(
    conv_repo: Annotated[ConversationRepository, Depends(get_conversation_repository)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ConversationMemoryService:
    return ConversationMemoryService(
        conv_repo=conv_repo,
        llm_provider=llm_provider,
        settings=settings,
    )


def get_conversation_service(
    conv_repo: Annotated[ConversationRepository, Depends(get_conversation_repository)],
    retrieval_repo: Annotated[RetrievalRepository, Depends(get_retrieval_repository)],
    rag_service: Annotated[RAGOrchestrationService, Depends(get_rag_service)],
    memory_service: Annotated[ConversationMemoryService, Depends(get_memory_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ConversationService:
    return ConversationService(
        conv_repo=conv_repo,
        retrieval_repo=retrieval_repo,
        rag_service=rag_service,
        memory_service=memory_service,
        settings=settings,
    )


def get_evaluation_dataset_repository(
    session: Annotated[Session, Depends(get_db)],
) -> EvaluationDatasetRepository:
    return EvaluationDatasetRepository(session)


def get_evaluation_dataset_service(
    repo: Annotated[EvaluationDatasetRepository, Depends(get_evaluation_dataset_repository)],
) -> EvaluationDatasetService:
    return EvaluationDatasetService(repo)


def get_evaluation_runner(request: Request) -> EvaluationRunner:
    return request.app.state.evaluation_runner


def get_evaluation_execution_service(
    repo: Annotated[EvaluationDatasetRepository, Depends(get_evaluation_dataset_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_evaluation_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> EvaluationExecutionService:
    return EvaluationExecutionService(repo=repo, runner=runner, settings=settings)


def get_access_token_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TokenPayload:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            "Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="authentication_required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return decode_token(
            credentials.credentials,
            expected_type="access",
            settings=settings,
            check_revoked=True,
        )
    except ValueError as exc:
        raise AppError(
            str(exc),
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="invalid_token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_user(
    claims: Annotated[TokenPayload, Depends(get_access_token_claims)],
    repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> User:
    try:
        user_id = uuid.UUID(claims.subject)
    except ValueError as exc:
        raise AppError(
            "Invalid authentication token subject.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="invalid_token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = repo.get_by_id(user_id)
    if user is None:
        raise AppError(
            "User account not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="invalid_token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise AppError(
            "This account has been deactivated.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="account_inactive",
        )
    return user
