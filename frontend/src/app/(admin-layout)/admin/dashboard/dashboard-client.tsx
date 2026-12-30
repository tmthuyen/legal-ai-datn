'use client';

import { useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ContactRound,
  MessagesSquare,
  MessageSquareText,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Timer,
  XCircle,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  XAxis,
  YAxis,
} from 'recharts';
import { ErrorState } from '@/components/common/ErrorState';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from '@/components/ui/chart';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { useAdminAnalytics } from '@/hooks/tankstack/useAdminAnalytics';
import { useAdminQaStats } from '@/hooks/tankstack/useAdminQa';
import type { QaAdminStats } from '@/shared/types/qa.types';
import type { LucideIcon } from 'lucide-react';

/** Một ô thống kê (nhãn + giá trị + icon) theo `AdminAnalytics`. */
interface StatCard {
  key: string;
  label: string;
  icon: LucideIcon;
  value: number;
}

const RUN_CHART_CONFIG = {
  total: { label: 'Tổng run', color: 'var(--chart-1)' },
  success: { label: 'Thành công', color: 'var(--chart-2)' },
  failed: { label: 'Thất bại', color: 'var(--chart-5)' },
} satisfies ChartConfig;

const FEEDBACK_CHART_CONFIG = {
  up: { label: 'Hữu ích', color: 'var(--chart-2)' },
  down: { label: 'Chưa tốt', color: 'var(--chart-5)' },
} satisfies ChartConfig;

const REASON_LABELS: Record<string, string> = {
  sai_can_cu: 'Sai căn cứ pháp lý',
  thieu_du_kien: 'Thiếu dữ kiện',
  ket_luan_sai: 'Kết luận sai',
  khong_lien_quan: 'Không liên quan',
  khac: 'Khác',
};

/** Chuẩn hoá ngày ISO thành nhãn ngắn dd/MM cho trục biểu đồ. */
function toDayLabel(date: string): string {
  const parts = date.split('-');
  if (parts.length !== 3) return date;
  return `${parts[2]}/${parts[1]}`;
}

/** Bảng dữ liệu fallback cho biểu đồ, đảm bảo accessibility khi không đọc được chart. */
function RunTrendTable({ data }: { data: QaAdminStats['dailyRuns'] }) {
  return (
    <details className="text-muted-foreground mt-2 text-xs">
      <summary className="cursor-pointer select-none">Xem bảng dữ liệu run</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-left">
          <thead>
            <tr className="border-b">
              <th className="py-1 pr-3 font-medium">Ngày</th>
              <th className="py-1 pr-3 font-medium">Tổng</th>
              <th className="py-1 pr-3 font-medium">Thành công</th>
              <th className="py-1 font-medium">Thất bại</th>
            </tr>
          </thead>
          <tbody>
            {data.map((item) => (
              <tr key={item.date} className="border-b last:border-0">
                <td className="py-1 pr-3">{item.date}</td>
                <td className="py-1 pr-3">{item.total}</td>
                <td className="py-1 pr-3">{item.success}</td>
                <td className="py-1">{item.failed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** Bảng dữ liệu fallback cho biểu đồ feedback. */
function FeedbackTrendTable({ data }: { data: QaAdminStats['dailyFeedback'] }) {
  return (
    <details className="text-muted-foreground mt-2 text-xs">
      <summary className="cursor-pointer select-none">Xem bảng dữ liệu feedback</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-left">
          <thead>
            <tr className="border-b">
              <th className="py-1 pr-3 font-medium">Ngày</th>
              <th className="py-1 pr-3 font-medium">Hữu ích</th>
              <th className="py-1 font-medium">Chưa tốt</th>
            </tr>
          </thead>
          <tbody>
            {data.map((item) => (
              <tr key={item.date} className="border-b last:border-0">
                <td className="py-1 pr-3">{item.date}</td>
                <td className="py-1 pr-3">{item.up}</td>
                <td className="py-1">{item.down}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** Khu vực thống kê run, feedback và biểu đồ xu hướng cho dashboard admin. */
function RunStatsSection() {
  const [days, setDays] = useState<7 | 30>(7);
  const stats = useAdminQaStats(days);

  if (stats.isLoading) {
    return (
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((index) => (
            <Skeleton key={index} className="h-28 w-full" />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      </div>
    );
  }

  if (stats.isError || !stats.data) {
    return (
      <ErrorState
        title="Không thể tải thống kê run"
        description="Vui lòng kiểm tra kết nối tới FastAPI và thử lại."
        onRetry={() => void stats.refetch()}
      />
    );
  }

  const data = stats.data;
  const runCards: Array<{ key: string; label: string; icon: LucideIcon; value: string | number }> = [
    { key: 'total-runs', label: 'Tổng run', icon: Activity, value: data.totalRuns },
    { key: 'success-runs', label: 'Thành công', icon: CheckCircle2, value: data.successRuns },
    { key: 'failed-runs', label: 'Thất bại', icon: XCircle, value: data.failedRuns },
    {
      key: 'avg-latency',
      label: 'Latency trung bình',
      icon: Timer,
      value:
        data.avgLatencyMs !== null ? `${(data.avgLatencyMs / 1000).toFixed(2)}s` : '—',
    },
    {
      key: 'verified-runs',
      label: 'Run có kiểm chứng',
      icon: ShieldCheck,
      value: data.runsWithVerification,
    },
    {
      key: 'missing-fact-runs',
      label: 'Run thiếu dữ kiện',
      icon: AlertTriangle,
      value: data.runsWithMissingFacts,
    },
  ];
  const satisfactionRate =
    data.feedbackTotal > 0
      ? `${((data.feedbackUp / data.feedbackTotal) * 100).toFixed(1)}%`
      : '—';
  const hasRunTrend = data.dailyRuns.some((item) => item.total > 0);
  const hasFeedbackTrend = data.dailyFeedback.some(
    (item) => item.up > 0 || item.down > 0,
  );
  const runTrendData = data.dailyRuns.map((item) => ({
    ...item,
    label: toDayLabel(item.date),
  }));
  const feedbackTrendData = data.dailyFeedback.map((item) => ({
    ...item,
    label: toDayLabel(item.date),
  }));
  const reasonEntries = Object.entries(data.feedbackByReason).filter(
    ([, count]) => count > 0,
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-base font-semibold">Thống kê run QA và feedback</h2>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant="secondary">content: {data.contentRuns}</Badge>
            <Badge variant="outline">scenario: {data.scenarioRuns}</Badge>
            {data.runningRuns > 0 ? (
              <Badge variant="outline">running: {data.runningRuns}</Badge>
            ) : null}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="stats-days" className="text-muted-foreground text-xs">
            Khoảng thời gian
          </label>
          <Select
            value={String(days)}
            onValueChange={(value) => setDays(value === '30' ? 30 : 7)}
          >
            <SelectTrigger id="stats-days" size="sm" className="w-32">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="7">7 ngày</SelectItem>
              <SelectItem value="30">30 ngày</SelectItem>
            </SelectContent>
          </Select>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void stats.refetch()}
            disabled={stats.isFetching}
          >
            Làm mới
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {runCards.map((stat) => (
          <Card key={stat.key}>
            <CardHeader className="flex flex-row items-center justify-between gap-2 pb-2">
              <CardTitle className="text-muted-foreground text-sm font-medium">
                {stat.label}
              </CardTitle>
              <div className="bg-primary/10 text-primary flex size-9 items-center justify-center rounded-lg">
                <stat.icon className="size-4" aria-hidden />
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-2xl font-bold">{stat.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-muted-foreground text-sm font-medium">
              Tổng feedback
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold">{data.feedbackTotal}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-muted-foreground flex items-center gap-1.5 text-sm font-medium">
              <ThumbsUp className="size-4 text-emerald-600" aria-hidden />
              Hữu ích
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold">{data.feedbackUp}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-muted-foreground flex items-center gap-1.5 text-sm font-medium">
              <ThumbsDown className="text-destructive size-4" aria-hidden />
              Chưa tốt
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold">{data.feedbackDown}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-muted-foreground text-sm font-medium">
              Tỷ lệ hài lòng
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold">{satisfactionRate}</p>
          </CardContent>
        </Card>
      </div>

      {reasonEntries.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Lý do feedback chưa tốt</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {reasonEntries.map(([reason, count]) => (
              <Badge key={reason} variant="outline">
                {REASON_LABELS[reason] ?? reason}: {count}
              </Badge>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Xu hướng run theo ngày ({days} ngày)
            </CardTitle>
          </CardHeader>
          <CardContent>
            {hasRunTrend ? (
              <>
                <div
                  role="img"
                  aria-label={`Biểu đồ xu hướng run ${days} ngày gần nhất`}
                >
                  <ChartContainer
                    config={RUN_CHART_CONFIG}
                    className="h-64 w-full"
                  >
                    <AreaChart data={runTrendData} accessibilityLayer>
                      <CartesianGrid vertical={false} />
                      <XAxis
                        dataKey="label"
                        tickLine={false}
                        axisLine={false}
                        tickMargin={8}
                      />
                      <YAxis allowDecimals={false} tickLine={false} axisLine={false} />
                      <ChartTooltip content={<ChartTooltipContent />} />
                      <ChartLegend content={<ChartLegendContent />} />
                      <Area
                        type="monotone"
                        dataKey="total"
                        stroke="var(--color-total)"
                        fill="var(--color-total)"
                        fillOpacity={0.15}
                        strokeWidth={2}
                      />
                      <Area
                        type="monotone"
                        dataKey="success"
                        stroke="var(--color-success)"
                        fill="var(--color-success)"
                        fillOpacity={0.15}
                        strokeWidth={2}
                      />
                      <Area
                        type="monotone"
                        dataKey="failed"
                        stroke="var(--color-failed)"
                        fill="var(--color-failed)"
                        fillOpacity={0.15}
                        strokeWidth={2}
                      />
                    </AreaChart>
                  </ChartContainer>
                </div>
                <RunTrendTable data={data.dailyRuns} />
              </>
            ) : (
              <p className="text-muted-foreground py-10 text-center text-sm">
                Chưa có run nào trong {days} ngày gần nhất.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Xu hướng feedback theo ngày ({days} ngày)
            </CardTitle>
          </CardHeader>
          <CardContent>
            {hasFeedbackTrend ? (
              <>
                <div
                  role="img"
                  aria-label={`Biểu đồ xu hướng feedback ${days} ngày gần nhất`}
                >
                  <ChartContainer
                    config={FEEDBACK_CHART_CONFIG}
                    className="h-64 w-full"
                  >
                    <AreaChart data={feedbackTrendData} accessibilityLayer>
                      <CartesianGrid vertical={false} />
                      <XAxis
                        dataKey="label"
                        tickLine={false}
                        axisLine={false}
                        tickMargin={8}
                      />
                      <YAxis allowDecimals={false} tickLine={false} axisLine={false} />
                      <ChartTooltip content={<ChartTooltipContent />} />
                      <ChartLegend content={<ChartLegendContent />} />
                      <Area
                        type="monotone"
                        dataKey="up"
                        stroke="var(--color-up)"
                        fill="var(--color-up)"
                        fillOpacity={0.15}
                        strokeWidth={2}
                      />
                      <Area
                        type="monotone"
                        dataKey="down"
                        stroke="var(--color-down)"
                        fill="var(--color-down)"
                        fillOpacity={0.15}
                        strokeWidth={2}
                      />
                    </AreaChart>
                  </ChartContainer>
                </div>
                <FeedbackTrendTable data={data.dailyFeedback} />
              </>
            ) : (
              <p className="text-muted-foreground py-10 text-center text-sm">
                Chưa có feedback nào trong {days} ngày gần nhất.
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/** Dashboard quản trị — tổng quan user/hội thoại/câu hỏi và thống kê QA/feedback. */
export function DashboardClient() {
  const analytics = useAdminAnalytics();

  if (analytics.isLoading) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {[0, 1, 2].map((index) => (
          <Skeleton key={index} className="h-32 w-full" />
        ))}
      </div>
    );
  }

  if (analytics.isError || !analytics.data) {
    return (
      <ErrorState
        title="Không thể tải thống kê"
        description="Vui lòng kiểm tra kết nối tới dịch vụ và thử lại."
        onRetry={() => analytics.refetch()}
      />
    );
  }

  const stats: StatCard[] = [
    { key: 'users', label: 'Người dùng', icon: ContactRound, value: analytics.data.totalUsers },
    {
      key: 'conversations',
      label: 'Hội thoại',
      icon: MessagesSquare,
      value: analytics.data.totalConversations,
    },
    {
      key: 'questions',
      label: 'Câu hỏi',
      icon: MessageSquareText,
      value: analytics.data.userMessages,
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {stats.map((stat) => (
          <Card key={stat.key}>
            <CardHeader className="flex flex-row items-center justify-between gap-2 pb-2">
              <CardTitle className="text-muted-foreground text-sm font-medium">
                {stat.label}
              </CardTitle>
              <div className="bg-primary/10 text-primary flex size-9 items-center justify-center rounded-lg">
                <stat.icon className="size-4" aria-hidden />
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-3xl font-bold">{stat.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <RunStatsSection />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Quản lý nhanh</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-3">
          <Link
            href="/admin/users"
            className="bg-muted/60 hover:bg-muted rounded-lg border px-4 py-2 text-sm font-medium transition-colors"
          >
            Quản lý người dùng
          </Link>
          <Link
            href="/admin/runs"
            className="bg-muted/60 hover:bg-muted rounded-lg border px-4 py-2 text-sm font-medium transition-colors"
          >
            Danh sách run QA
          </Link>
          <Link
            href="/admin/config"
            className="bg-muted/60 hover:bg-muted rounded-lg border px-4 py-2 text-sm font-medium transition-colors"
          >
            Cấu hình hệ thống
          </Link>
          <Link
            href="/admin/health"
            className="bg-muted/60 hover:bg-muted rounded-lg border px-4 py-2 text-sm font-medium transition-colors"
          >
            Trạng thái hệ thống
          </Link>
          <Link
            href="/qa"
            className="bg-muted/60 hover:bg-muted rounded-lg border px-4 py-2 text-sm font-medium transition-colors"
          >
            Thử hỏi đáp pháp luật
          </Link>
        </CardContent>
      </Card>
    </div>
  );
}
