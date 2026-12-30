'use client';

import {
  CheckCircle2,
  Cpu,
  Loader2,
  MemoryStick,
  RefreshCw,
  Timer,
  XCircle,
} from 'lucide-react';
import { ErrorState } from '@/components/common/ErrorState';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { useAdminHealth } from '@/hooks/tankstack/useAdminQa';

/** Hiển thị trạng thái boolean với icon và nhãn rõ ràng. */
function BooleanStatus({
  label,
  value,
}: {
  label: string;
  value: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-md border px-3 py-2 text-sm">
      <span>{label}</span>
      <span className="flex items-center gap-1.5 text-xs font-medium">
        {value ? (
          <>
            <CheckCircle2 className="size-4 text-emerald-600" aria-hidden />
            Sẵn sàng
          </>
        ) : (
          <>
            <XCircle className="text-destructive size-4" aria-hidden />
            Chưa sẵn sàng
          </>
        )}
      </span>
    </div>
  );
}

/** Định dạng số giây thành chuỗi ngày/giờ/phút dễ đọc. */
function formatUptime(seconds?: number | null): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) {
    return '—';
  }
  const total = Math.max(0, Math.floor(seconds));
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const parts: string[] = [];
  if (days > 0) parts.push(`${days} ngày`);
  if (hours > 0) parts.push(`${hours} giờ`);
  parts.push(`${minutes} phút`);
  return parts.join(' ');
}

/** Hiển thị một chỉ số phần trăm kèm thanh tiến độ có nhãn text. */
function UsageBar({
  label,
  percent,
  detail,
}: {
  label: string;
  percent?: number | null;
  detail?: string;
}) {
  const safePercent =
    percent === null || percent === undefined || !Number.isFinite(percent)
      ? null
      : Math.min(100, Math.max(0, percent));
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-medium">
          {safePercent === null ? '—' : `${safePercent.toFixed(1)}%`}
        </span>
      </div>
      <div
        className="bg-muted h-2 w-full overflow-hidden rounded-full"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={safePercent === null ? undefined : Math.round(safePercent)}
      >
        <div
          className="bg-primary h-full rounded-full transition-[width]"
          style={{ width: `${safePercent ?? 0}%` }}
        />
      </div>
      {detail ? <p className="text-muted-foreground text-xs">{detail}</p> : null}
    </div>
  );
}

/** Trang health admin — trạng thái dịch vụ, kết nối và tài nguyên CPU/RAM. */
export function HealthClient() {
  const health = useAdminHealth();

  if (health.isLoading) {
    return (
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Skeleton className="h-52 w-full" />
        <Skeleton className="h-52 w-full" />
        <Skeleton className="h-52 w-full" />
      </div>
    );
  }

  if (health.isError || !health.data) {
    return (
      <ErrorState
        title="Không thể tải trạng thái hệ thống"
        description="Vui lòng kiểm tra kết nối tới FastAPI và thử lại."
        onRetry={() => void health.refetch()}
      />
    );
  }

  const data = health.data;
  const isOk = data.status === 'ok';
  const ramDetail =
    data.ramUsedMb !== undefined &&
    data.ramUsedMb !== null &&
    data.ramTotalMb !== undefined &&
    data.ramTotalMb !== null
      ? `${data.ramUsedMb.toFixed(0)} MB / ${data.ramTotalMb.toFixed(0)} MB`
      : undefined;

  return (
    <div className="flex flex-col gap-4" aria-busy={health.isFetching}>
      <div className="flex justify-end">
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="cursor-pointer"
          onClick={() => void health.refetch()}
          disabled={health.isFetching}
        >
          {health.isFetching ? (
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
          ) : (
            <RefreshCw className="size-3.5" aria-hidden />
          )}
          Làm mới
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between gap-2 text-base">
              Dịch vụ
              <Badge variant={isOk ? 'default' : 'secondary'}>{data.status}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            <p>
              <span className="text-muted-foreground">Tên ứng dụng: </span>
              {data.appName}
            </p>
            <p>
              <span className="text-muted-foreground">Phiên bản: </span>
              {data.appVersion}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Kết nối</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            <BooleanStatus label="Services dùng chung" value={data.servicesReady} />
            <BooleanStatus label="Neo4j" value={data.neo4jConnected} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Timer className="size-4" aria-hidden />
              Tài nguyên hệ thống
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-1">
              <div className="text-muted-foreground flex items-center gap-1.5 text-xs">
                <Timer className="size-3.5" aria-hidden />
                Uptime
              </div>
              <p className="text-lg font-semibold">
                {formatUptime(data.uptimeSeconds)}
              </p>
            </div>
            <UsageBar
              label="CPU"
              percent={data.cpuPercent}
              detail={undefined}
            />
            <UsageBar label="RAM" percent={data.ramPercent} detail={ramDetail} />
            <p className="text-muted-foreground flex items-center gap-1.5 text-xs">
              <Cpu className="size-3.5" aria-hidden />
              <MemoryStick className="size-3.5" aria-hidden />
              Số liệu theo môi trường backend đang chạy (local/container).
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
