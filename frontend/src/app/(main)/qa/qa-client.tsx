'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import {
  Bot,
  Loader2,
  MessageSquarePlus,
  Scale,
  Send,
  Sparkles,
  User as UserIcon,
} from 'lucide-react';
import RequireAuth from '@/components/auth/require-auth';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import SmartScrollButton from '@/components/common/SmartScrollButon';
import { RagMessageItem } from '@/components/legal/rag-message';
import Spining from '@/components/loading/spining';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import {
  useCreateQaConversation,
  useQaConversations,
  useQaMessagesInfinite,
  useQaRuns,
  useQaSync,
} from '@/hooks/tankstack/useQaHistory';
import { parseAxiosError } from '@/lib/axiosClient';
import { useAuthStore } from '@/stores/auth.store';
import type { QaMode, QaSyncResult, RagMessage } from '@/shared/types/qa.types';

const SUGGESTED_QUESTIONS = [
  'Người 14 tuổi gây thiệt hại thì ai phải bồi thường?',
  'Giao dịch dân sự có hiệu lực khi nào?',
  'Chủ sở hữu nguồn nguy hiểm cao độ có trách nhiệm gì?',
];

const MESSAGE_PAGE_SIZE = 50;
const SELECTED_CONVERSATION_LOOKUP_LIMIT = 100;

interface SyncExchange {
  input: string;
  result: QaSyncResult;
}

/** Snapshot sync dùng tạm khi lịch sử chưa kịp refetch sau khi gửi câu hỏi. */
function toMessagesFromSync(exchange: SyncExchange): RagMessage[] {
  const { input, result } = exchange;
  const createdAt = new Date().toISOString();
  return [
    {
      id: result.userMessageId,
      conversationId: result.conversationId,
      sender: 'user',
      content: input,
      citations: null,
      metadata: null,
      createdAt,
    },
    {
      id: result.assistantMessageId,
      conversationId: result.conversationId,
      sender: 'assistant',
      content: result.answer,
      citations: result.citations,
      metadata: {
        mode: result.mode,
        runCode: result.runCode,
        relevantLaws: result.relevantLaws,
        relevantDocuments: result.relevantDocuments,
        usage: result.usage,
      },
      createdAt,
    },
  ];
}

/** Trang hỏi đáp chính — dùng sync API (`/ai/qa/sync`), có auth. */
export function QaClient({ conversationId = null }: { conversationId?: string | null }) {
  return (
    <RequireAuth>
      <QaWorkspace activeConversationId={conversationId} />
    </RequireAuth>
  );
}

function QaWorkspace({ activeConversationId }: { activeConversationId: string | null }) {
  const accessToken = useAuthStore((state) => state.accessToken);
  const router = useRouter();

  const [mode, setMode] = useState<QaMode>('content');
  const [input, setInput] = useState('');
  const [syncExchange, setSyncExchange] = useState<SyncExchange | null>(null);
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const conversations = useQaConversations({
    page: 1,
    limit: SELECTED_CONVERSATION_LOOKUP_LIMIT,
    enabled: !!accessToken,
  });
  const messages = useQaMessagesInfinite({
    conversationId: activeConversationId,
    limit: MESSAGE_PAGE_SIZE,
  });
  const runs = useQaRuns({ conversationId: activeConversationId });
  const syncMutation = useQaSync();
  const createMutation = useCreateQaConversation();

  const conversationItems = conversations.data?.items ?? [];
  const selectedConversation =
    conversationItems.find((item) => item.id === activeConversationId) ?? null;
  const historyMessages = messages.data?.pages.flatMap((page) => page.items) ?? [];
  const lastMessagePage = messages.data?.pages[messages.data.pages.length - 1];
  const snapshotMessages =
    syncExchange && syncExchange.result.conversationId === activeConversationId
      ? toMessagesFromSync(syncExchange)
      : [];
  const displayMessages = historyMessages.length > 0 ? historyMessages : snapshotMessages;
  const runCodeByMessageId = new Map<string, string>();
  for (const run of runs.data?.items ?? []) {
    if (run.assistantMessageId) {
      runCodeByMessageId.set(run.assistantMessageId, run.runCode);
    }
  }
  const isBusy = syncMutation.isPending || createMutation.isPending;

  useEffect(() => {
    if (selectedConversation) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setMode(selectedConversation.mode);
    }
  }, [selectedConversation]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPendingQuestion(null);
    setSubmitError(null);
    setInput('');
    setSyncExchange((previous) =>
      previous && previous.result.conversationId === activeConversationId ? previous : null,
    );
  }, [activeConversationId]);

  useEffect(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' });
  }, [displayMessages.length, activeConversationId, pendingQuestion]);

  const handleCreateConversation = async () => {
    if (isBusy || pendingQuestion) return;
    setSubmitError(null);
    try {
      const response = await createMutation.mutateAsync({ mode });
      const conversation = response.result;
      if (!conversation) {
        setSubmitError(response.message || 'Không thể tạo cuộc trò chuyện.');
        return;
      }
      router.push(`/qa/${conversation.id}`);
    } catch (error) {
      setSubmitError(parseAxiosError(error).message || 'Không thể tạo cuộc trò chuyện.');
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const content = input.trim();
    if (!content || isBusy || pendingQuestion) return;

    setSubmitError(null);
    setPendingQuestion(content);
    setInput('');

    try {
      let conversationId = activeConversationId;
      if (!conversationId) {
        const createResponse = await createMutation.mutateAsync({ mode });
        const created = createResponse.result;
        if (!created) {
          throw new Error(createResponse.message || 'Không thể tạo cuộc trò chuyện.');
        }
        conversationId = created.id;
        setMode(created.mode);
      }

      const response = await syncMutation.mutateAsync({
        input: content,
        mode,
        conversationId,
      });
      const result = response.result;
      if (!result) {
        throw new Error(response.message || 'Không nhận được câu trả lời.');
      }

      setSyncExchange({ input: content, result });
      setPendingQuestion(null);
      if (result.conversationId !== activeConversationId) {
        router.replace(`/qa/${result.conversationId}`);
      }
    } catch (error) {
      setPendingQuestion(null);
      setSubmitError(parseAxiosError(error).message || 'Không thể gửi câu hỏi.');
    }
  };

  const title = selectedConversation?.title ?? (activeConversationId ? 'Hội thoại' : 'Cuộc hội thoại mới');

  return (
    <div className="animate-fade-in flex w-full flex-col pb-10">
      <Card className="flex flex-col gap-0 py-0">
        <CardHeader className="flex flex-row items-center justify-between gap-2 space-y-0 border-b px-4 py-3">
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            <Scale className="text-primary size-4" aria-hidden />
            {title}
            <Badge variant="secondary" className="ml-1">
              {activeConversationId ? 'Đã lưu' : 'Chưa lưu'}
            </Badge>
          </CardTitle>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="cursor-pointer"
            onClick={() => void handleCreateConversation()}
            disabled={isBusy || !!pendingQuestion}
          >
            {createMutation.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <MessageSquarePlus className="size-4" aria-hidden />
            )}
            Cuộc trò chuyện mới
          </Button>
        </CardHeader>

        <CardContent className="flex flex-col gap-0 p-0">
          <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2">
            <span className="text-muted-foreground shrink-0 text-xs font-medium">Chế độ</span>
            <Select value={mode} onValueChange={(value) => setMode(value as QaMode)}>
              <SelectTrigger
                className="w-full cursor-pointer sm:w-56"
                aria-label="Chọn chế độ hỏi đáp"
              >
                <SelectValue placeholder="Chọn chế độ" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="content">Content QA — nội dung pháp lý</SelectItem>
                <SelectItem value="scenario">Scenario QA — tình huống</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="px-4 py-4">
              {activeConversationId &&
              messages.isLoading &&
              !syncExchange &&
              !pendingQuestion &&
              displayMessages.length === 0 ? (
                <Spining isLocalLoading />
              ) : messages.isError &&
                !syncExchange &&
                !pendingQuestion &&
                displayMessages.length === 0 ? (
                <ErrorState
                  title="Không thể tải lịch sử tin nhắn"
                  description="Vui lòng thử lại."
                  onRetry={() => void messages.refetch()}
                />
              ) : displayMessages.length === 0 && !pendingQuestion ? (
                <EmptyState
                  icon={Sparkles}
                  title="Chưa có câu trả lời"
                  description="Nhập câu hỏi pháp luật bên dưới để bắt đầu."
                  className="border-none"
                />
              ) : (
                <div className="flex flex-col gap-6">
                  {displayMessages.map((message) => (
                    <RagMessageItem
                      key={message.id}
                      message={message}
                      runCode={runCodeByMessageId.get(message.id) ?? null}
                    />
                  ))}

                  {pendingQuestion ? (
                    <>
                      <div className="flex w-full justify-end gap-3">
                        <div className="flex max-w-[85%] min-w-0 flex-col items-end gap-2">
                          <div className="bg-primary text-primary-foreground border-primary rounded-2xl rounded-tr-sm border px-4 py-2.5 text-sm leading-relaxed">
                            <p className="whitespace-pre-line">{pendingQuestion}</p>
                          </div>
                          <div className="text-muted-foreground px-1 text-[11px]">Bạn</div>
                        </div>
                        <div className="bg-secondary text-secondary-foreground flex size-8 shrink-0 items-center justify-center rounded-full">
                          <UserIcon className="size-4" aria-hidden />
                        </div>
                      </div>

                      <div className="flex w-full justify-start gap-3" aria-live="polite">
                        <div className="bg-primary/10 text-primary flex size-8 shrink-0 items-center justify-center rounded-full">
                          <Bot className="size-4" aria-hidden />
                        </div>
                        <div className="bg-card text-card-foreground flex max-w-[85%] min-w-0 items-center gap-2 rounded-2xl rounded-tl-sm border px-4 py-3 text-sm">
                          <Loader2 className="text-primary size-4 animate-spin" aria-hidden />
                          <span>Đang xử lý câu hỏi...</span>
                        </div>
                      </div>
                    </>
                  ) : null}
                </div>
              )}
          </div>

          {messages.hasNextPage ? (
            <div className="flex items-center justify-center border-t py-2">
              <Button
                variant="ghost"
                size="sm"
                disabled={messages.isFetchingNextPage}
                onClick={() => void messages.fetchNextPage()}
              >
                {messages.isFetchingNextPage ? (
                  <Loader2 className="mr-2 size-4 animate-spin" aria-hidden />
                ) : null}
                Xem thêm tin nhắn
              </Button>
            </div>
          ) : null}

          {submitError ? (
            <div
              role="alert"
              className="border-destructive/20 bg-destructive/10 text-destructive mx-4 mt-3 rounded-lg border p-3 text-sm"
            >
              {submitError}
            </div>
          ) : null}

          <form
            onSubmit={handleSubmit}
            className="bg-card sticky bottom-[calc(4rem+env(safe-area-inset-bottom))] z-20 flex flex-col gap-2 border-t px-4 py-3 md:bottom-0"
          >
            <Textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Nhập câu hỏi pháp luật..."
              className="min-h-20 resize-y"
              disabled={isBusy || !!pendingQuestion}
              aria-label="Câu hỏi pháp luật"
            />
            {displayMessages.length === 0 && !pendingQuestion && !isBusy ? (
              <div className="flex flex-wrap gap-2" aria-label="Câu hỏi gợi ý">
                {SUGGESTED_QUESTIONS.map((question) => (
                  <button
                    key={question}
                    type="button"
                    onClick={() => setInput(question)}
                    className="bg-muted/60 hover:bg-muted focus-visible:ring-ring cursor-pointer rounded-full border px-3 py-1 text-xs transition-colors focus-visible:ring-2 focus-visible:outline-none"
                  >
                    {question}
                  </button>
                ))}
              </div>
            ) : null}
            <div className="flex items-center justify-between gap-2">
              <span className="text-muted-foreground text-xs">
                {lastMessagePage && lastMessagePage.pagination.totalPages > 1
                  ? `${lastMessagePage.pagination.page}/${lastMessagePage.pagination.totalPages} trang tin nhắn`
                  : 'Câu trả lời kèm trích dẫn nguồn luật'}
              </span>
              <Button type="submit" disabled={!input.trim() || isBusy || !!pendingQuestion}>
                {isBusy || pendingQuestion ? (
                  <Loader2 className="mr-2 size-4 animate-spin" aria-hidden />
                ) : (
                  <Send className="mr-2 size-4" aria-hidden />
                )}
                Gửi câu hỏi
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
      <SmartScrollButton mode="only-down" className="fixed right-4 bottom-44 z-30 md:right-8" />
    </div>
  );
}
