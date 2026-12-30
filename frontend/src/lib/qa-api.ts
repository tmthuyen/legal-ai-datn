import axiosClient from '@/lib/axiosClient';
import type { ApiPaginatedResponse, ApiResponse } from '@/shared/types/api.types';
import type {
  QaAdminRunSummary,
  QaAdminStats,
  QaConversationCreateRequest,
  QaConversationUpdateRequest,
  QaFeedback,
  QaFeedbackUpsertRequest,
  QaRunDetail,
  QaRunSummary,
  QaSyncRequest,
  QaSyncResult,
  RagConversation,
  RagMessage,
} from '@/shared/types/qa.types';

/**
 * Client API QA theo Contract V2 — gọi public path qua gateway (`/api/v1/ai/qa/**`).
 * Dùng lại `axiosClient`: interceptor gắn Bearer/refresh và response đã camelCase,
 * nên không chuyển đổi field lần nữa ở tầng này.
 */
export const qaApi = {
  /**
   * `POST /ai/qa/sync` — luồng hỏi đáp chính của `/qa`, có auth và ghi DB.
   * Trả nguyên envelope để caller đọc `result`/`message`.
   */
  syncQa: async (payload: QaSyncRequest): Promise<ApiResponse<QaSyncResult>> => {
    const { data } = await axiosClient.post('/ai/qa/sync', payload);
    return data;
  },

  /**
   * `GET /ai/qa/conversations` — danh sách hội thoại có phân trang, có auth.
   */
  listQaConversations: async (params?: {
    page?: number;
    limit?: number;
  }): Promise<ApiPaginatedResponse<RagConversation[]>> => {
    const { data } = await axiosClient.get('/ai/qa/conversations', { params });
    return data;
  },

  /**
   * `GET /ai/qa/conversations/:id/messages` — lịch sử tin nhắn có phân trang, có auth.
   */
  getQaMessages: async (
    conversationId: string,
    params?: { page?: number; limit?: number },
  ): Promise<ApiPaginatedResponse<RagMessage[]>> => {
    const { data } = await axiosClient.get(`/ai/qa/conversations/${conversationId}/messages`, {
      params,
    });
    return data;
  },

  /**
   * `GET /ai/qa/conversations/:id/runs` — danh sách run của hội thoại, có auth.
   */
  listQaRuns: async (
    conversationId: string,
    params?: { page?: number; limit?: number },
  ): Promise<ApiPaginatedResponse<QaRunSummary[]>> => {
    const { data } = await axiosClient.get(`/ai/qa/conversations/${conversationId}/runs`, {
      params,
    });
    return data;
  },

  /**
   * `GET /ai/qa/runs/:runCode` — chi tiết run kèm steps, có auth.
   */
  getQaRunDetail: async (runCode: string): Promise<ApiResponse<QaRunDetail>> => {
    const { data } = await axiosClient.get(`/ai/qa/runs/${encodeURIComponent(runCode)}`);
    return data;
  },

  /**
   * `GET /ai/qa/admin/runs` — danh sách run toàn hệ thống cho admin.
   */
  listAdminRuns: async (params?: {
    page?: number;
    limit?: number;
    mode?: string;
    status?: string;
    user?: string;
    fromDate?: string;
    toDate?: string;
  }): Promise<ApiPaginatedResponse<QaAdminRunSummary[]>> => {
    const { data } = await axiosClient.get('/ai/qa/admin/runs', { params });
    return data;
  },

  /** `PUT /ai/qa/messages/:id/feedback` — tạo/cập nhật feedback cho câu trả lời assistant. */
  upsertQaFeedback: async (
    messageId: string,
    payload: QaFeedbackUpsertRequest,
  ): Promise<ApiResponse<QaFeedback>> => {
    const { data } = await axiosClient.put(
      `/ai/qa/messages/${encodeURIComponent(messageId)}/feedback`,
      payload,
    );
    return data;
  },

  /** `DELETE /ai/qa/messages/:id/feedback` — xoá feedback của owner. */
  deleteQaFeedback: async (messageId: string): Promise<ApiResponse<null>> => {
    const { data } = await axiosClient.delete(
      `/ai/qa/messages/${encodeURIComponent(messageId)}/feedback`,
    );
    return data;
  },

  /**
   * `GET /ai/qa/admin/stats` — thống kê run và feedback cho dashboard admin.
   */
  getAdminStats: async (params?: { days?: number }): Promise<ApiResponse<QaAdminStats>> => {
    const { data } = await axiosClient.get('/ai/qa/admin/stats', { params });
    return data;
  },

  /**
   * `POST /ai/qa/conversations` — tạo hội thoại mới, có auth.
   */
  createQaConversation: async (
    payload: QaConversationCreateRequest = {},
  ): Promise<ApiResponse<RagConversation>> => {
    const { data } = await axiosClient.post('/ai/qa/conversations', payload);
    return data;
  },

  /**
   * `PATCH /ai/qa/conversations/:id` — đổi tên hội thoại, chỉ chủ sở hữu, có auth.
   */
  renameQaConversation: async (
    conversationId: string,
    payload: QaConversationUpdateRequest,
  ): Promise<ApiResponse<RagConversation>> => {
    const { data } = await axiosClient.patch(`/ai/qa/conversations/${conversationId}`, payload);
    return data;
  },

  /**
   * `DELETE /ai/qa/conversations/:id` — soft delete, chỉ chủ sở hữu, có auth.
   */
  deleteQaConversation: async (conversationId: string): Promise<ApiResponse<null>> => {
    const { data } = await axiosClient.delete(`/ai/qa/conversations/${conversationId}`);
    return data;
  },
};
