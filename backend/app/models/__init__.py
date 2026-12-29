"""Export all ORM models so Alembic target_metadata discovers every table."""

from app.models.conversation import Citation, Conversation, Message
from app.models.document import ChunkEmbedding, Document, DocumentChunk, DocumentPermission
from app.models.evaluation import (
    EvaluationDataset,
    EvaluationDatasetItem,
    EvaluationResult,
    EvaluationRun,
)
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User

__all__ = [
    "ChunkEmbedding",
    "Citation",
    "Conversation",
    "Document",
    "DocumentChunk",
    "DocumentPermission",
    "EvaluationDataset",
    "EvaluationDatasetItem",
    "EvaluationResult",
    "EvaluationRun",
    "KnowledgeBase",
    "Message",
    "User",
]
