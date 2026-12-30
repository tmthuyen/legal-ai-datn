'use client';

import { useState } from 'react';
import { Eye, Filter, RotateCcw } from 'lucide-react';
import { CrudTableSkeleton, DataTable, type DataTableColumn } from '@/components/admin/data-table';
import { DataPagination } from '@/components/common/DataPagination';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { useAdminRuns } from '@/hooks/tankstack/useAdminQa';
import { useQaRunDetail } from '@/hooks/tankstack/useQaHistory';
import type { QaAdminRunSummary, QaRunStep } from '@/shared/types/qa.types';
import dateTimeUtils from '@/shared/utils/formatting';

interface AppliedFilters {
  mode: string;
  status: string;
  user: string;
  fromDate: string;
  toDate: string;
}

const EMPTY_FILTERS: AppliedFilters = {
  mode: '',
  status: '',
  user: '',
  fromDate: '',
  toDate: '',
};

function getUserLabel(run: QaAdminRunSummary): string {
  if (run.userEmail) return run.userEmail;
  if (run.userUsername) return run.userUsername;
  if (run.userFullName) return run.userFullName;
  return '—';
}

function statusVariant(status: string): 'default' | 'destructive' | 'secondary' | 'outline' {
  if (status === 'success') return 'default';
  if (status === 'failed') return 'destructive';
  if (status === 'running') return 'secondary';
  return 'outline';
}

function StepCard({ step }: { step: QaRunStep }) {
  const shouldOpen = step.stepName === 'fact_extraction' || step.stepName === 'verification';
  return (
    <details open={shouldOpen} className="rounded-lg border bg-card p-3 text-xs">
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 font-medium">
        <span className="font-mono">{step.stepOrder}. {step.stepName}</span>
        <Badge variant="outline">{step.status}</Badge>
        {step.latencyMs !== null ? (
          <span className="text-muted-foreground font-normal">
            {(step.latencyMs / 1000).toFixed(2)}s
          </span>
        ) : null}
      </summary>
      <div className="mt-2 flex flex-col gap-2">
        {step.errorMessage ? (
          <p className="text-destructive break-words">{step.errorMessage}</p>
        ) : null}
        {step.outputData ? (
          <pre className="bg-muted/40 max-h-80 overflow-auto rounded-md p-2 text-[11px] break-words whitespace-pre-wrap">
            {JSON.stringify(step.outputData, null, 2)}
          </pre>
        ) : (
          <p className="text-muted-foreground">Không có outputData.</p>
        )}
      </div>
    </details>
  );
}

function RunDetailContent({ runCode }: { runCode: string }) {
  const detail = useQaRunDetail({ runCode, enabled: true });

  if (detail.isLoading) {
    return <CrudTableSkeleton />;
  }
  if (detail.isError || !detail.data) {
    return (
      <ErrorState
        title="Không thể tải chi tiết run"
        description="Vui lòng thử lại."
        onRetry={() => void detail.refetch()}
      />
    );
  }

  const run = detail.data;
  return (
    <div className="flex min-w-0 flex-col gap-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={statusVariant(run.status)}>{run.status}</Badge>
        <Badge variant="secondary">{run.mode}</Badge>
        <span className="text-muted-foreground text-xs">
          {dateTimeUtils.formatDateTime(run.createdAt)}
        </span>
        {run.latencyMs !== null ? (
          <span className="text-muted-foreground text-xs">
            {(run.latencyMs / 1000).toFixed(2)}s
          </span>
        ) : null}
      </div>

      <div className="flex min-w-0 flex-col gap-1">
        <p className="text-muted-foreground text-xs font-semibold uppercase">Câu hỏi</p>
        <p className="rounded-md border bg-muted/20 p-2 text-sm break-words whitespace-pre-line">
          {run.input}
        </p>
      </div>

      <div className="flex min-w-0 flex-col gap-1">
        <p className="text-muted-foreground text-xs font-semibold uppercase">Câu trả lời</p>
        <p className="rounded-md border bg-muted/20 p-2 text-sm break-words whitespace-pre-line">
          {run.answer || '—'}
        </p>
      </div>

      {run.errorMessage ? (
        <div className="border-destructive/20 bg-destructive/10 text-destructive rounded-md border p-2 text-xs break-words">
          {run.errorMessage}
        </div>
      ) : null}

      <div className="flex flex-col gap-2">
        <p className="text-muted-foreground text-xs font-semibold uppercase">
          Steps ({run.steps.length})
        </p>
        {run.steps.map((step) => (
          <StepCard key={`${step.stepOrder}-${step.stepName}`} step={step} />
        ))}
      </div>
    </div>
  );
}

/** Bảng run QA toàn hệ thống với bộ lọc và sheet chi tiết. */
export function RunsClient() {
  const [page, setPage] = useState(1);
  const [modeInput, setModeInput] = useState('');
  const [statusInput, setStatusInput] = useState('');
  const [userInput, setUserInput] = useState('');
  const [fromDateInput, setFromDateInput] = useState('');
  const [toDateInput, setToDateInput] = useState('');
  const [applied, setApplied] = useState<AppliedFilters>(EMPTY_FILTERS);
  const [selectedRunCode, setSelectedRunCode] = useState<string | null>(null);

  const runs = useAdminRuns({
    page,
    limit: 20,
    mode: applied.mode,
    status: applied.status,
    user: applied.user,
    fromDate: applied.fromDate,
    toDate: applied.toDate,
  });

  const items = runs.data?.items ?? [];

  const applyFilters = () => {
    setApplied({
      mode: modeInput,
      status: statusInput,
      user: userInput.trim(),
      fromDate: fromDateInput,
      toDate: toDateInput,
    });
    setPage(1);
  };

  const resetFilters = () => {
    setModeInput('');
    setStatusInput('');
    setUserInput('');
    setFromDateInput('');
    setToDateInput('');
    setApplied(EMPTY_FILTERS);
    setPage(1);
  };

  const columns: DataTableColumn<QaAdminRunSummary>[] = [
    {
      key: 'runCode',
      header: 'Run code',
      render: (run) => <span className="font-mono text-xs break-all">{run.runCode}</span>,
    },
    {
      key: 'mode',
      header: 'Mode',
      render: (run) => <Badge variant="secondary">{run.mode}</Badge>,
    },
    {
      key: 'status',
      header: 'Trạng thái',
      render: (run) => <Badge variant={statusVariant(run.status)}>{run.status}</Badge>,
    },
    {
      key: 'user',
      header: 'Người dùng',
      hideOnMobile: true,
      render: (run) => (
        <div className="flex flex-col text-xs">
          <span className="break-all">{getUserLabel(run)}</span>
          {run.userUsername &&
          run.userEmail &&
          run.userUsername !== run.userEmail ? (
            <span className="text-muted-foreground break-all">{run.userUsername}</span>
          ) : null}
        </div>
      ),
    },
    {
      key: 'latency',
      header: 'Latency',
      render: (run) =>
        run.latencyMs !== null ? `${(run.latencyMs / 1000).toFixed(2)}s` : '—',
    },
    {
      key: 'createdAt',
      header: 'Thời gian',
      hideOnMobile: true,
      render: (run) => dateTimeUtils.formatDateTime(run.createdAt),
    },
    {
      key: 'input',
      header: 'Câu hỏi',
      render: (run) => (
        <p className="max-w-xs truncate text-xs" title={run.inputPreview}>
          {run.inputPreview || '—'}
        </p>
      ),
    },
  ];

  return (
    <div className="flex w-full flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3 rounded-lg border p-3">
        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground text-xs">Mode</span>
          <Select
            value={modeInput || 'all'}
            onValueChange={(value) => setModeInput(value === 'all' ? '' : value)}
          >
            <SelectTrigger className="w-36" aria-label="Lọc theo mode">
              <SelectValue placeholder="Tất cả" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Tất cả</SelectItem>
              <SelectItem value="content">content</SelectItem>
              <SelectItem value="scenario">scenario</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground text-xs">Trạng thái</span>
          <Select
            value={statusInput || 'all'}
            onValueChange={(value) => setStatusInput(value === 'all' ? '' : value)}
          >
            <SelectTrigger className="w-36" aria-label="Lọc theo trạng thái">
              <SelectValue placeholder="Tất cả" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Tất cả</SelectItem>
              <SelectItem value="success">success</SelectItem>
              <SelectItem value="failed">failed</SelectItem>
              <SelectItem value="running">running</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground text-xs">Người dùng</span>
          <Input
            value={userInput}
            onChange={(event) => setUserInput(event.target.value)}
            placeholder="Email, username hoặc họ tên"
            className="w-64"
            aria-label="Tìm theo email, username hoặc họ tên người dùng"
          />
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground text-xs">Từ ngày</span>
          <Input
            type="date"
            value={fromDateInput}
            onChange={(event) => setFromDateInput(event.target.value)}
            className="w-40"
            aria-label="Từ ngày"
          />
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground text-xs">Đến ngày</span>
          <Input
            type="date"
            value={toDateInput}
            onChange={(event) => setToDateInput(event.target.value)}
            className="w-40"
            aria-label="Đến ngày"
          />
        </div>

        <div className="flex items-center gap-2">
          <Button type="button" onClick={applyFilters} className="cursor-pointer">
            <Filter className="size-4" aria-hidden />
            Lọc
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={resetFilters}
            className="cursor-pointer"
          >
            <RotateCcw className="size-4" aria-hidden />
            Xóa lọc
          </Button>
        </div>
      </div>

      {runs.isLoading ? (
        <CrudTableSkeleton />
      ) : runs.isError ? (
        <ErrorState
          title="Không thể tải danh sách run"
          description="Vui lòng kiểm tra kết nối và thử lại."
          onRetry={() => void runs.refetch()}
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            items={items}
            rowKey={(run) => run.runCode}
            extraActions={[
              {
                label: 'Xem chi tiết',
                icon: <Eye className="size-4" aria-hidden />,
                onClick: (run) => setSelectedRunCode(run.runCode),
              },
            ]}
            empty={
              <EmptyState
                title="Không có run nào"
                description="Thử đổi bộ lọc hoặc chưa có run nào được tạo."
              />
            }
          />
          {runs.data ? (
            <DataPagination
              page={runs.data.pagination.page}
              totalPages={runs.data.pagination.totalPages}
              total={runs.data.pagination.total}
              onPageChange={setPage}
              disabled={runs.isFetching}
              ariaLabel="Phân trang run"
            />
          ) : null}
        </>
      )}

      <Sheet
        open={selectedRunCode !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedRunCode(null);
        }}
      >
        <SheetContent
          side="right"
          className="bg-popover w-[92vw] max-w-2xl overflow-y-auto sm:w-[78vw] lg:w-[640px]"
        >
          <div className="flex min-w-0 flex-col gap-4 p-4">
            <SheetHeader className="p-0">
              <SheetTitle className="font-mono text-base break-all">
                {selectedRunCode}
              </SheetTitle>
              <SheetDescription>Chi tiết run, facts và kết quả kiểm chứng.</SheetDescription>
            </SheetHeader>
            {selectedRunCode ? <RunDetailContent runCode={selectedRunCode} /> : null}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
