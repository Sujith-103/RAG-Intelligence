export type ThemeMode = "dark" | "light" | "system";
export type RetrievalStrategy = "dense" | "keyword" | "hybrid";
export type AnswerMode = "concise" | "detailed" | "summarize" | "compare" | "explain";
export type ResponseLength = "short" | "balanced" | "comprehensive";

export interface UserSettings {
  theme?: ThemeMode;
  default_top_k?: number;
  default_retrieval_strategy?: RetrievalStrategy;
  default_answer_mode?: AnswerMode;
  default_rerank_enabled?: boolean;
  default_response_length?: ResponseLength;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  settings_json: UserSettings;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserProfile;
}

export interface DatabaseComponentStatus {
  status: "up" | "down";
  pgvector_available: boolean;
  latency_ms: number | null;
  error: string | null;
}

export interface ProviderConfigSummary {
  embedding_provider: string;
  embedding_model: string;
  embedding_dim: number;
  llm_provider: string;
  llm_model: string;
  llm_configured: boolean;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  database: DatabaseComponentStatus;
  providers: ProviderConfigSummary;
}

export interface KnowledgeBase {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeBaseListResponse {
  items: KnowledgeBase[];
  total: number;
}

export interface KnowledgeBasePayload {
  name: string;
  description?: string | null;
}

export type DocumentStatus = "pending" | "processing" | "indexed" | "failed";
export type DocumentSourceType = "pdf" | "docx" | "txt" | "md";

export interface DocumentItem {
  id: string;
  knowledge_base_id: string | null;
  owner_id: string;
  title: string;
  original_filename: string | null;
  source_type: DocumentSourceType | string;
  mime_type: string | null;
  file_size_bytes: number | null;
  page_count: number | null;
  chunk_count: number;
  status: DocumentStatus;
  error_message: string | null;
  metadata_json: Record<string, unknown>;
  processed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentUploadResponse {
  document: DocumentItem;
  job_dispatched: boolean;
}

export interface DocumentListResponse {
  items: DocumentItem[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface DocumentStatusResponse {
  id: string;
  knowledge_base_id: string | null;
  status: DocumentStatus;
  page_count: number | null;
  chunk_count: number;
  error_message: string | null;
  processed_at: string | null;
  updated_at: string;
}

export interface DocumentChunk {
  id: string;
  chunk_index: number;
  content: string;
  token_count: number;
  page_number: number | null;
  section_heading: string | null;
  metadata_json: Record<string, unknown>;
}

export interface DocumentChunkListResponse {
  items: DocumentChunk[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: Array<{ field?: string; message?: string }> | Record<string, unknown>;
  };
}

export interface SearchRequest {
  query: string;
  strategy?: RetrievalStrategy;
  top_k?: number;
  similarity_threshold?: number;
  document_ids?: string[];
  rerank?: boolean;
  mmr_diversity?: boolean;
}

export interface RetrievalChunkResult {
  chunk_id: string;
  document_id: string;
  knowledge_base_id: string | null;
  chunk_index: number;
  content: string;
  score: number;
  distance: number | null;
  source_filename: string;
  page_number: number | null;
  section_heading: string | null;
  token_count: number;
  retrieval_method: RetrievalStrategy;
  metadata: Record<string, unknown>;
}

export interface RetrievalResponse {
  query: string;
  strategy: RetrievalStrategy;
  results: RetrievalChunkResult[];
  result_count: number;
  latency_ms: number;
  metadata: Record<string, unknown>;
}

export interface MessageCitation {
  id?: string;
  citation_index: number;
  document_id: string | null;
  chunk_id: string | null;
  document_title: string;
  page_number: number | null;
  section_heading: string | null;
  excerpt: string;
  score: number | null;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  token_count: number;
  model_used: string | null;
  retrieval_strategy: string | null;
  retrieval_latency_ms: number | null;
  generation_latency_ms: number | null;
  insufficient_evidence: boolean;
  citations: MessageCitation[];
  created_at: string;
}

export interface Conversation {
  id: string;
  user_id: string;
  knowledge_base_id: string | null;
  title: string;
  is_archived: boolean;
  mode: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationListResponse {
  items: Conversation[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface ConversationDetailResponse {
  conversation: Conversation;
  messages: ChatMessage[];
  total_messages: number;
}

export interface EvidenceIndicators {
  supporting_source_count: number;
  distinct_document_count: number;
  context_chunk_count: number;
  citation_coverage_ratio: number | null;
  insufficient_evidence: boolean;
  potential_conflict_detected: boolean;
}

export interface MemoryStatusResponse {
  conversation_id: string;
  summary: string | null;
  summary_up_to_message_id: string | null;
  total_messages: number;
  summarized: boolean;
  reason: string | null;
}

export interface ChatTurnResponse {
  conversation: Conversation;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  answer_mode?: AnswerMode;
  insufficient_evidence: boolean;
  unverified_citation_markers: number[];
  evidence_indicators?: EvidenceIndicators | null;
  provider: string | null;
  usage: {
    prompt_tokens: number | null;
    completion_tokens: number | null;
    total_tokens: number | null;
  } | null;
}

export interface StreamStartEvent {
  conversation_id: string;
  retrieval_strategy: RetrievalStrategy;
  retrieval_latency_ms: number;
  insufficient_evidence: boolean;
}

export interface StreamCitationEvent {
  citation_id: number;
  document_id: string;
  chunk_id: string;
  source_filename: string;
  page_number: number | null;
  section_heading: string | null;
  excerpt: string;
  score: number | null;
  retrieval_method: string;
}

// Phase 6 — Evaluation & Dashboard
export type EvaluationRunStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

export interface EvaluationDataset {
  id: string;
  owner_id: string;
  knowledge_base_id: string | null;
  name: string;
  description: string | null;
  case_count: number;
  created_at: string;
  updated_at: string;
}

export interface EvaluationDatasetListResponse {
  items: EvaluationDataset[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface EvaluationCase {
  id: string;
  dataset_id: string;
  question: string;
  expected_answer: string | null;
  expected_document_ids: string[];
  expected_chunk_ids: string[];
  expected_source_references: string[];
  tags: string[];
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface EvaluationDatasetDetailResponse {
  dataset: EvaluationDataset;
  cases: EvaluationCase[];
  total_cases: number;
}

export interface EvaluationMetricAggregate {
  count: number;
  mean: number | null;
  min: number | null;
  max: number | null;
  median: number | null;
}

export interface EvaluationRun {
  id: string;
  dataset_id: string;
  owner_id: string;
  knowledge_base_id: string | null;
  strategy: RetrievalStrategy;
  top_k: number;
  reranker_enabled: boolean;
  llm_provider: string | null;
  status: EvaluationRunStatus;
  config_json: Record<string, unknown>;
  metrics_json: Record<string, unknown>;
  total_cases: number;
  completed_cases: number;
  failed_cases: number;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvaluationRunListResponse {
  items: EvaluationRun[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface EvaluationResultItem {
  id: string;
  run_id: string;
  item_id: string;
  retrieved_chunk_ids_json: string[];
  retrieved_document_ids_json: string[];
  precision_at_k: number | null;
  recall_at_k: number | null;
  reciprocal_rank: number | null;
  hit_at_k: number | null;
  ndcg_at_k: number | null;
  citation_coverage: number | null;
  faithfulness_score: number | null;
  faithfulness_method: string;
  chunk_metrics_json: Record<string, unknown>;
  answer_metrics_json: Record<string, unknown>;
  retrieval_latency_ms: number | null;
  generation_latency_ms: number | null;
  answer_text: string | null;
  error_message: string | null;
  created_at: string;
}

export interface EvaluationResultListResponse {
  items: EvaluationResultItem[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface EvaluationOverviewResponse {
  total_datasets: number;
  total_runs: number;
  completed_runs: number;
  failed_runs: number;
  active_runs: number;
  latest_run: EvaluationRun | null;
}

export interface EvaluationRunCreatePayload {
  dataset_id: string;
  knowledge_base_id?: string | null;
  strategy: RetrievalStrategy;
  top_k: number;
  similarity_threshold?: number | null;
  rerank: boolean;
  mmr_diversity: boolean;
  generate_answers: boolean;
  answer_mode: AnswerMode;
}
