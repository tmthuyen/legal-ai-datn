import { qaApi } from '@/lib/qa-api';
import { parseAxiosError } from '@/lib/axiosClient';
import type { Pagination } from '@/shared/types/api.types';
import type {
  QaConversationCreateRequest,
  QaConversationUpdateRequest,
  QaFeedbackUpsertRequest,
  QaRunDetail,
  QaRunSummary,
  QaSyncRequest,
  RagConversation,
  RagMessage,
} from '@/shared/types/qa.types';
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

/** QueryKey gốc của domain QA V2 — invalidate theo root khi sync/xoá. */
export const QA_HISTORY_QUERY_KEY = 'qa-history';

/** Kết quả danh sách phân trang (items + pagination từ envelope). */
export interface QaListResult<T> {
  items: T[];
  pagination: Pagination;
}

/** Danh sách hội thoại RAG (`GET /ai/qa/conversations`, có auth). */
export function useQaConversations(params: {
  page?: number;
  limit?: number;
  enabled?: boolean;
}) {
  const { page = 1, limit = 20, enabled = true } = params;
  return useQuery({
    queryKey: [QA_HISTORY_QUERY_KEY, 'conversations', page, limit],
    queryFn: async (): Promise<QaListResult<RagConversation>> => {
      const response = await qaApi.listQaConversations({ page, limit });
      return { items: response.result ?? [], pagination: response.pagination };
    },
    enabled,
    staleTime: 1000 * 30,
    placeholderData: (previous) => previous,
  });
}

/** Lịch sử tin nhắn dạng infinite — dùng cho nút "Xem thêm" khi paginated. */
export function useQaMessagesInfinite(params: {
  conversationId: string | null;
  limit?: number;
}) {
  const { conversationId, limit = 50 } = params;
  return useInfiniteQuery({
    queryKey: [QA_HISTORY_QUERY_KEY, 'messages-infinite', conversationId, limit],
    queryFn: async ({ pageParam }): Promise<QaListResult<RagMessage>> => {
      const response = await qaApi.getQaMessages(conversationId as string, {
        page: pageParam,
        limit,
      });
      return { items: response.result ?? [], pagination: response.pagination };
    },
    initialPageParam: 1,
    getNextPageParam: (lastPage) =>
      lastPage.pagination.page < lastPage.pagination.totalPages
        ? lastPage.pagination.page + 1
        : undefined,
    enabled: !!conversationId,
    staleTime: 1000 * 15,
  });
}

/** Danh sách run của hội thoại (`GET /ai/qa/conversations/:id/runs`, có auth). */
export function useQaRuns(params: {
  conversationId: string | null;
  page?: number;
  limit?: number;
}) {
  const { conversationId, page = 1, limit = 100 } = params;
  return useQuery({
    queryKey: [QA_HISTORY_QUERY_KEY, 'runs', conversationId, page, limit],
    queryFn: async (): Promise<QaListResult<QaRunSummary>> => {
      const response = await qaApi.listQaRuns(conversationId as string, { page, limit });
      return { items: response.result ?? [], pagination: response.pagination };
    },
    enabled: !!conversationId,
    staleTime: 1000 * 15,
  });
}

/** Chi tiết một run (`GET /ai/qa/runs/:runCode`, có auth). */
export function useQaRunDetail(params: { runCode: string | null; enabled?: boolean }) {
  const { runCode, enabled = true } = params;
  return useQuery({
    queryKey: [QA_HISTORY_QUERY_KEY, 'run-detail', runCode],
    queryFn: async (): Promise<QaRunDetail | null> => {
      const response = await qaApi.getQaRunDetail(runCode as string);
      return response.result ?? null;
    },
    enabled: enabled && !!runCode,
    staleTime: 1000 * 30,
  });
}

/** Gửi câu hỏi sync (`POST /ai/qa/sync`) — luồng chính của `/qa`. */
export function useQaSync() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: QaSyncRequest) => qaApi.syncQa(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [QA_HISTORY_QUERY_KEY] });
    },
  });
}

/** Tạo/cập nhật feedback cho câu trả lời assistant (`PUT /ai/qa/messages/:id/feedback`). */
export function useUpsertQaFeedback() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      messageId,
      payload,
    }: {
      messageId: string;
      payload: QaFeedbackUpsertRequest;
    }) => qaApi.upsertQaFeedback(messageId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [QA_HISTORY_QUERY_KEY] });
      void queryClient.invalidateQueries({ queryKey: ['admin-qa', 'stats'] });
    },
    onError: (error) => {
      toast.error(parseAxiosError(error).message || 'Không thể lưu feedback.');
    },
  });
}

/** Xoá feedback của owner (`DELETE /ai/qa/messages/:id/feedback`). */
export function useDeleteQaFeedback() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (messageId: string) => qaApi.deleteQaFeedback(messageId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [QA_HISTORY_QUERY_KEY] });
      void queryClient.invalidateQueries({ queryKey: ['admin-qa', 'stats'] });
    },
    onError: (error) => {
      toast.error(parseAxiosError(error).message || 'Không thể xoá feedback.');
    },
  });
}

/** Tạo hội thoại mới (`POST /ai/qa/conversations`) — có auth. */
export function useCreateQaConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: QaConversationCreateRequest = {}) =>
      qaApi.createQaConversation(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [QA_HISTORY_QUERY_KEY] });
    },
    onError: (error) => {
      toast.error(parseAxiosError(error).message || 'Không thể tạo cuộc trò chuyện.');
    },
  });
}

/** Đổi tên hội thoại (`PATCH /ai/qa/conversations/:id`) — chỉ chủ sở hữu. */
export function useRenameQaConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      conversationId,
      payload,
    }: {
      conversationId: string;
      payload: QaConversationUpdateRequest;
    }) => qaApi.renameQaConversation(conversationId, payload),
    onSuccess: (response) => {
      toast.success(response.message || 'Đã đổi tên cuộc trò chuyện.');
      void queryClient.invalidateQueries({ queryKey: [QA_HISTORY_QUERY_KEY] });
    },
    onError: (error) => {
      toast.error(parseAxiosError(error).message || 'Không thể đổi tên cuộc trò chuyện.');
    },
  });
}

/** Xoá hội thoại (`DELETE /ai/qa/conversations/:id`) — chỉ chủ sở hữu. */
export function useDeleteQaConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) => qaApi.deleteQaConversation(conversationId),
    onSuccess: (response) => {
      toast.success(response.message || 'Đã xóa cuộc trò chuyện.');
      void queryClient.invalidateQueries({ queryKey: [QA_HISTORY_QUERY_KEY] });
    },
    onError: (error) => {
      toast.error(parseAxiosError(error).message || 'Không thể xóa cuộc trò chuyện.');
    },
  });
}
