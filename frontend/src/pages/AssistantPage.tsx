import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PanelLeft, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { AdvancedControlsPanel } from "../features/assistant/AdvancedControlsPanel";
import { ConversationSidebar } from "../features/assistant/ConversationSidebar";
import { KnowledgeBasePicker } from "../features/assistant/KnowledgeBasePicker";
import { MessageComposer } from "../features/assistant/MessageComposer";
import { MessageList } from "../features/assistant/MessageList";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";
import type {
  AnswerMode,
  ChatMessage,
  Conversation,
  EvidenceIndicators,
  MessageCitation,
  RetrievalStrategy,
} from "../types/api";

export function AssistantPage() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const userSettings = useAuthStore((s) => s.user?.settings_json);
  const defaultStrategy: RetrievalStrategy = userSettings?.default_retrieval_strategy ?? "hybrid";
  const defaultAnswerMode: AnswerMode = userSettings?.default_answer_mode ?? "detailed";
  const defaultTopK: number = userSettings?.default_top_k ?? 5;
  const defaultRerank: boolean = userSettings?.default_rerank_enabled ?? false;
  const pushToast = useToastStore((s) => s.push);
  const queryClient = useQueryClient();

  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [selectedKbId, setSelectedKbId] = useState("");
  const [strategy, setStrategy] = useState<RetrievalStrategy>(defaultStrategy);
  const [answerMode, setAnswerMode] = useState<AnswerMode>(defaultAnswerMode);
  const [topK, setTopK] = useState<number>(defaultTopK);
  const [rerank, setRerank] = useState<boolean>(defaultRerank);
  const [mmrDiversity, setMmrDiversity] = useState(false);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [indicatorsByMsgId, setIndicatorsByMsgId] = useState<Record<string, EvidenceIndicators>>(
    {},
  );
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Conversation | null>(null);

  // Local streaming state
  const [isStreaming, setIsStreaming] = useState(false);
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [streamingText, setStreamingText] = useState("");
  const [streamingCitations, setStreamingCitations] = useState<MessageCitation[]>([]);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [failedQuestion, setFailedQuestion] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const kbQuery = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: () => api.listKnowledgeBases(accessToken!),
    enabled: Boolean(accessToken),
  });

  const convsQuery = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api.listConversations(accessToken!, 1, 50),
    enabled: Boolean(accessToken),
  });

  const detailQuery = useQuery({
    queryKey: ["conversation", activeConvId],
    queryFn: () => api.getConversation(accessToken!, activeConvId!),
    enabled: Boolean(accessToken && activeConvId),
  });

  const kbDocsQuery = useQuery({
    queryKey: ["kb-documents-filter", selectedKbId],
    queryFn: () => api.listDocuments(accessToken!, selectedKbId, { page: 1, page_size: 50 }),
    enabled: Boolean(accessToken && selectedKbId),
  });

  const memoryQuery = useQuery({
    queryKey: ["conversation-memory", activeConvId],
    queryFn: () => api.getConversationMemory(accessToken!, activeConvId!),
    enabled: Boolean(accessToken && activeConvId),
  });

  const kbs = kbQuery.data?.items ?? [];
  const conversations = convsQuery.data?.items ?? [];
  const kbDocuments = kbDocsQuery.data?.items ?? [];

  useEffect(() => {
    setSelectedDocIds([]);
  }, [selectedKbId]);

  useEffect(() => {
    if (!selectedKbId && kbs.length > 0) {
      setSelectedKbId(kbs[0].id);
    }
  }, [kbs, selectedKbId]);

  useEffect(() => {
    const convKb = detailQuery.data?.conversation.knowledge_base_id;
    if (convKb && kbs.some((kb) => kb.id === convKb)) {
      setSelectedKbId(convKb);
    }
  }, [detailQuery.data?.conversation.knowledge_base_id, kbs]);

  const createConvMutation = useMutation({
    mutationFn: (kbId: string) => api.createConversation(accessToken!, kbId),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setActiveConvId(created.id);
      setStreamError(null);
      setFailedQuestion(null);
      setMobileDrawerOpen(false);
    },
    onError: (err) => {
      pushToast(
        err instanceof ApiError ? err.message : "Could not create conversation.",
        "error",
      );
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.updateConversation(accessToken!, id, { title }),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["conversation", updated.id] });
      pushToast("Conversation renamed.", "success");
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Rename failed.", "error");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (conv: Conversation) => api.deleteConversation(accessToken!, conv.id),
    onSuccess: (_data, conv) => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      if (activeConvId === conv.id) {
        setActiveConvId(null);
      }
      setDeleteTarget(null);
      pushToast("Conversation deleted.", "success");
    },
    onError: (err) => {
      setDeleteTarget(null);
      pushToast(err instanceof ApiError ? err.message : "Delete failed.", "error");
    },
  });

  const summarizeMemoryMutation = useMutation({
    mutationFn: () => api.summarizeConversationMemory(accessToken!, activeConvId!, true),
    onSuccess: (status) => {
      void queryClient.invalidateQueries({ queryKey: ["conversation-memory", activeConvId] });
      pushToast(
        status.summarized ? "Conversation summary updated." : "Summary is already up to date.",
        "success",
      );
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Could not summarize memory.", "error");
    },
  });

  const clearMemoryMutation = useMutation({
    mutationFn: () => api.clearConversationMemory(accessToken!, activeConvId!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversation-memory", activeConvId] });
      pushToast("Conversation summary cleared. Message history preserved.", "success");
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Could not clear memory.", "error");
    },
  });

  const handleStop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setIsStreaming(false);
    setPendingQuestion(null);
    setStreamingText("");
    setStreamingCitations([]);
  };

  const handleSend = async (question: string) => {
    if (!accessToken || !selectedKbId) return;

    setStreamError(null);
    setFailedQuestion(null);
    setPendingQuestion(question);
    setStreamingText("");
    setStreamingCitations([]);
    setIsStreaming(true);

    let convId = activeConvId;
    try {
      if (!convId) {
        const created = await api.createConversation(accessToken, selectedKbId);
        convId = created.id;
        setActiveConvId(created.id);
        void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      }

      const controller = new AbortController();
      abortRef.current = controller;

      let receivedTerminal = false;
      await api.streamConversationMessage(
        accessToken,
        convId,
        {
          question,
          strategy,
          answer_mode: answerMode,
          top_k: topK,
          knowledge_base_id: selectedKbId,
          ...(selectedDocIds.length > 0 ? { document_ids: selectedDocIds } : {}),
          rerank,
          mmr_diversity: mmrDiversity,
        },
        {
          onToken: (text) => {
            setStreamingText((prev) => prev + text);
          },
          onCitation: (cite) => {
            setStreamingCitations((prev) => [
              ...prev,
              {
                citation_index: cite.citation_id,
                document_id: cite.document_id,
                chunk_id: cite.chunk_id,
                document_title: cite.source_filename,
                page_number: cite.page_number,
                section_heading: cite.section_heading,
                excerpt: cite.excerpt,
                score: cite.score,
              },
            ]);
          },
          onComplete: (turn) => {
            receivedTerminal = true;
            if (turn.evidence_indicators && turn.assistant_message?.id) {
              setIndicatorsByMsgId((prev) => ({
                ...prev,
                [turn.assistant_message.id]: turn.evidence_indicators!,
              }));
            }
            void queryClient.invalidateQueries({ queryKey: ["conversations"] });
            void queryClient.invalidateQueries({ queryKey: ["conversation", turn.conversation.id] });
            void queryClient.invalidateQueries({
              queryKey: ["conversation-memory", turn.conversation.id],
            });
          },
          onError: (_code, message) => {
            receivedTerminal = true;
            setStreamError(message);
            setFailedQuestion(question);
          },
        },
        controller.signal,
      );

      if (!receivedTerminal && !controller.signal.aborted) {
        setStreamError("Stream ended before the answer completed.");
        setFailedQuestion(question);
      }
    } catch (err) {
      if ((err as { name?: string })?.name !== "AbortError") {
        setStreamError(
          err instanceof ApiError ? err.message : "Failed to generate answer. Please retry.",
        );
        setFailedQuestion(question);
      }
    } finally {
      abortRef.current = null;
      setIsStreaming(false);
      setPendingQuestion(null);
      setStreamingText("");
      setStreamingCitations([]);
    }
  };

  const messages: ChatMessage[] = activeConvId ? (detailQuery.data?.messages ?? []) : [];
  const activeKbMissing =
    Boolean(detailQuery.data?.conversation && detailQuery.data.conversation.knowledge_base_id === null);

  const sidebar = (
    <ConversationSidebar
      conversations={conversations}
      activeId={activeConvId}
      loading={convsQuery.isLoading}
      creating={createConvMutation.isPending}
      canCreate={Boolean(selectedKbId)}
      onSelect={(conv) => {
        if (isStreaming) handleStop();
        setActiveConvId(conv.id);
        setStreamError(null);
        setFailedQuestion(null);
        setMobileDrawerOpen(false);
      }}
      onCreate={() => {
        if (selectedKbId) createConvMutation.mutate(selectedKbId);
      }}
      onRename={(id, title) => renameMutation.mutate({ id, title })}
      onDelete={(conv) => setDeleteTarget(conv)}
    />
  );

  return (
    <div
      className="surface-card flex h-[calc(100vh-7.5rem)] min-h-[520px] overflow-hidden rounded-2xl"
    >
      {/* Desktop conversation sidebar */}
      <aside
        className="hidden w-64 shrink-0 border-r md:block"
        style={{
          backgroundColor: "var(--bg-sidebar)",
          borderColor: "var(--border-subtle)",
        }}
      >
        {sidebar}
      </aside>

      {/* Mobile conversation drawer */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <button
            type="button"
            aria-label="Close conversations overlay"
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileDrawerOpen(false)}
          />
          <aside
            className="relative z-10 flex h-full w-72 flex-col border-r"
            style={{
              backgroundColor: "var(--bg-sidebar)",
              borderColor: "var(--border-subtle)",
            }}
          >
            <div
              className="flex items-center justify-between border-b px-3 py-2.5"
              style={{ borderColor: "var(--border-subtle)" }}
            >
              <span className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
                Conversations
              </span>
              <button
                type="button"
                aria-label="Close conversations drawer"
                onClick={() => setMobileDrawerOpen(false)}
                style={{ color: "var(--text-secondary)" }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="min-h-0 flex-1">{sidebar}</div>
          </aside>
        </div>
      )}

      {/* Main chat pane */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div
          className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(true)}
              aria-label="Open conversations"
              className="rounded-lg border p-1.5 md:hidden"
              style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
            >
              <PanelLeft className="h-4 w-4" />
            </button>
            <span
              className="truncate text-sm font-semibold"
              style={{ color: "var(--text-primary)" }}
            >
              {detailQuery.data?.conversation.title ?? "New chat"}
            </span>
          </div>

          <KnowledgeBasePicker
            knowledgeBases={kbs}
            selectedKbId={selectedKbId}
            strategy={strategy}
            onSelectKb={setSelectedKbId}
            onSelectStrategy={setStrategy}
            kbMissing={activeKbMissing}
          />
        </div>

        {activeKbMissing && (
          <div
            className="border-b px-4 py-2 text-xs"
            style={{
              backgroundColor: "var(--status-warn-soft)",
              borderColor: "var(--border-subtle)",
              color: "var(--status-warn)",
            }}
          >
            The original knowledge base for this conversation was deleted. Select another
            knowledge base above to ask follow-up questions.
          </div>
        )}

        <AdvancedControlsPanel
          strategy={strategy}
          answerMode={answerMode}
          topK={topK}
          rerank={rerank}
          mmrDiversity={mmrDiversity}
          selectedDocIds={selectedDocIds}
          documents={kbDocuments}
          hasActiveConversation={Boolean(activeConvId)}
          memory={memoryQuery.data ?? null}
          summarizingMemory={summarizeMemoryMutation.isPending}
          clearingMemory={clearMemoryMutation.isPending}
          onChangeStrategy={setStrategy}
          onChangeAnswerMode={setAnswerMode}
          onChangeTopK={setTopK}
          onChangeRerank={setRerank}
          onChangeMmrDiversity={setMmrDiversity}
          onToggleDocument={(docId) =>
            setSelectedDocIds((prev) =>
              prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
            )
          }
          onClearDocuments={() => setSelectedDocIds([])}
          onResetDefaults={() => {
            setStrategy(defaultStrategy);
            setAnswerMode(defaultAnswerMode);
            setTopK(defaultTopK);
            setRerank(defaultRerank);
            setMmrDiversity(false);
            setSelectedDocIds([]);
          }}
          onSummarizeMemory={() => summarizeMemoryMutation.mutate()}
          onClearMemory={() => clearMemoryMutation.mutate()}
        />

        <MessageList
          messages={messages}
          indicatorsByMsgId={indicatorsByMsgId}
          pendingUserQuestion={pendingQuestion}
          streamingText={streamingText}
          streamingCitations={streamingCitations}
          isStreaming={isStreaming}
          failedQuestion={failedQuestion}
          errorMessage={streamError}
          onRetryFailed={(q) => void handleSend(q)}
        />

        <MessageComposer
          disabled={!selectedKbId}
          isStreaming={isStreaming}
          onSend={(q) => void handleSend(q)}
          onStop={handleStop}
        />
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={`Delete "${deleteTarget?.title ?? ""}"?`}
        description="This permanently deletes this conversation and all saved messages and citations."
        confirmLabel="Delete conversation"
        destructive
        busy={deleteMutation.isPending}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) deleteMutation.mutate(deleteTarget);
        }}
      />
    </div>
  );
}
