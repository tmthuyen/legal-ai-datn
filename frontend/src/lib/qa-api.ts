import axiosClient from '@/lib/axiosClient';
import type { ApiPaginatedResponse, ApiResponse } from '@/shared/types/api.types';
import type {
  QaConversationCreateRequest,
  QaConversationUpdateRequest,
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
