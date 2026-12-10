import { ApiPaginatedResponse, ApiResponse, User } from '@/shared/types/api.types';
import axiosClient from '../lib/axiosClient';

export const qaApi = {
  /**
   * Hỏi đáp pháp luật có Streaming
   *
   * POST /qa/ask
   */
  qaAsk: async (input: string): Promise<ApiResponse<{ answer: string }>> => {
    const { data } = await axiosClient.post('/qa/ask', { input });
    return data;
  },
};
