"""Root router for API v1."""

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    conversations,
    documents,
    evaluations,
    health,
    knowledge_bases,
    retrieval,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(knowledge_bases.router)
api_router.include_router(documents.router)
api_router.include_router(retrieval.router)
api_router.include_router(conversations.router)
api_router.include_router(evaluations.router)
