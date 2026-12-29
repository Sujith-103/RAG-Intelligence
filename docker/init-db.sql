-- Enables required PostgreSQL extensions for RAG Intelligence.
-- Executed automatically when the pgdata volume is first initialized.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
