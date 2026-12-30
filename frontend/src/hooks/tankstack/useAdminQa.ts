import { adminApi } from '@/lib/admin-api';
import { parseAxiosError } from '@/lib/axiosClient';
import { qaApi } from '@/lib/qa-api';
import type { Pagination } from '@/shared/types/api.types';
import type {
  QaAdminRunSummary,
  QaAdminStats,
  QaHealthStatus,
  QaRuntimeConfig,
} from '@/shared/types/qa.types';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

/** QueryKey gốc của domain quản trị QA/config/health. */
export const ADMIN_QA_QUERY_KEY = 'admin-qa';

export interface AdminRunsListResult {
  items: QaAdminRunSummary[];
  pagination: Pagination;
}

/** Danh sách run toàn hệ thống cho admin. */
export function useAdminRuns(params: {
  page?: number;
  limit?: number;
  mode?: string;
  status?: string;
  user?: string;
  fromDate?: string;
  toDate?: string;
}) {
  const {
    page = 1,
    limit = 20,
    mode,
    status,
    user,
    fromDate,
    toDate,
  } = params;
  return useQuery({
    queryKey: [
      ADMIN_QA_QUERY_KEY,
      'runs',
      page,
      limit,
      mode,
      status,
      user,
      fromDate,
      toDate,
    ],
    queryFn: async (): Promise<AdminRunsListResult> => {
      const response = await qaApi.listAdminRuns({
        page,
        limit,
        mode: mode || undefined,
        status: status || undefined,
        user: user || undefined,
        fromDate: fromDate || undefined,
        toDate: toDate || undefined,
      });
      return { items: response.result ?? [], pagination: response.pagination };
    },
    staleTime: 1000 * 15,
    placeholderData: (previous) => previous,
  });
}

/** Thống kê run và feedback cho dashboard admin theo số ngày xu hướng. */
export function useAdminQaStats(days = 7) {
  return useQuery({
    queryKey: [ADMIN_QA_QUERY_KEY, 'stats', days],
    queryFn: async (): Promise<QaAdminStats> => {
      const response = await qaApi.getAdminStats({ days });
      if (!response.result) {
        throw new Error('Không có dữ liệu thống kê run.');
      }
      return response.result;
    },
    staleTime: 1000 * 30,
    placeholderData: (previous) => previous,
  });
}

/** Đọc JSON cấu hình runtime thô. */
export function useAdminConfig() {
  return useQuery({
    queryKey: [ADMIN_QA_QUERY_KEY, 'config'],
    queryFn: (): Promise<QaRuntimeConfig> => adminApi.getConfigJson(),
    staleTime: 1000 * 30,
  });
}

/** Lưu JSON cấu hình runtime. */
export function useUpdateAdminConfig() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (config: QaRuntimeConfig) => adminApi.updateConfigJson(config),
    onSuccess: (response) => {
      toast.success(response.message || 'Đã lưu cấu hình.');
      return queryClient.invalidateQueries({ queryKey: [ADMIN_QA_QUERY_KEY, 'config'] });
    },
    onError: (error) => {
      toast.error(parseAxiosError(error).message || 'Không thể lưu cấu hình.');
    },
  });
}

/** Trạng thái health đơn giản từ FastAPI. */
export function useAdminHealth() {
  return useQuery({
    queryKey: [ADMIN_QA_QUERY_KEY, 'health'],
    queryFn: async (): Promise<QaHealthStatus> => {
      const response = await adminApi.getHealth();
      if (!response.result) {
        throw new Error('Không có dữ liệu trạng thái hệ thống.');
      }
      return response.result;
    },
    staleTime: 1000 * 10,
  });
}
