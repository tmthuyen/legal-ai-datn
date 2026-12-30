import axiosClient from '@/lib/axiosClient';
import type { ApiResponse } from '@/shared/types/api.types';
import type { QaHealthStatus, QaRuntimeConfig } from '@/shared/types/qa.types';

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function parseRawConfigEnvelope(data: unknown): QaRuntimeConfig {
  const parsed: unknown = typeof data === 'string' ? JSON.parse(data) : data;
  if (isRecord(parsed) && isRecord(parsed.result)) {
    return parsed.result;
  }
  if (isRecord(parsed)) {
    return parsed;
  }
  throw new Error('Dữ liệu cấu hình không hợp lệ.');
}

/** API quản trị gọi FastAPI qua gateway `/api/v1/ai/**`. */
export const adminApi = {
  /**
   * `GET /ai/config` — đọc JSON cấu hình thô (giữ snake_case đúng như backend).
   * Tắt transformResponse để interceptor camelCase không làm đổi key JSON cần sửa.
   */
  getConfigJson: async (): Promise<QaRuntimeConfig> => {
    const { data } = await axiosClient.get('/ai/config', {
      transformResponse: [(raw) => raw],
    });
    return parseRawConfigEnvelope(data);
  },

  /**
   * `PUT /ai/config` — lưu JSON cấu hình đã sửa.
   */
  updateConfigJson: async (
    config: QaRuntimeConfig,
  ): Promise<ApiResponse<Record<string, unknown>>> => {
    const { data } = await axiosClient.put('/ai/config', config);
    return data;
  },

  /**
   * `GET /ai/health` — trạng thái đơn giản của FastAPI/Neo4j.
   */
  getHealth: async (): Promise<ApiResponse<QaHealthStatus>> => {
    const { data } = await axiosClient.get('/ai/health');
    return data;
  },
};
