'use client';

import { useState } from 'react';
import { Loader2, RotateCcw, Save } from 'lucide-react';
import { ErrorState } from '@/components/common/ErrorState';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import { useAdminConfig, useUpdateAdminConfig } from '@/hooks/tankstack/useAdminQa';
import type { QaRuntimeConfig } from '@/shared/types/qa.types';

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function ConfigEditor({ initialConfig }: { initialConfig: QaRuntimeConfig }) {
  const initialText = JSON.stringify(initialConfig, null, 2);
  const [text, setText] = useState(initialText);
  const [parseError, setParseError] = useState<string | null>(null);
  const updateConfig = useUpdateAdminConfig();

  const handleSave = async () => {
    setParseError(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch {
      setParseError('JSON không hợp lệ. Vui lòng kiểm tra lại cú pháp.');
      return;
    }
    if (!isRecord(parsed)) {
      setParseError('Cấu hình phải là một JSON object.');
      return;
    }
    if (!('task_params' in parsed) || !('serving' in parsed)) {
      setParseError('JSON cần giữ hai trường bắt buộc: task_params và serving.');
      return;
    }
    await updateConfig.mutateAsync(parsed);
  };

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div className="flex flex-col gap-1">
            <CardTitle className="text-base">Cấu hình JSON</CardTitle>
            <p className="text-muted-foreground text-xs">
              Sửa trực tiếp JSON rồi bấm Lưu. Một số cấu hình (model/reranker khởi tạo lúc
              startup) cần restart backend để áp dụng hoàn toàn.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="cursor-pointer"
              onClick={() => {
                setText(initialText);
                setParseError(null);
              }}
              disabled={updateConfig.isPending || text === initialText}
            >
              <RotateCcw className="size-3.5" aria-hidden />
              Hoàn tác
            </Button>
            <Button
              type="button"
              size="sm"
              className="cursor-pointer"
              onClick={() => void handleSave()}
              disabled={updateConfig.isPending || text === initialText}
            >
              {updateConfig.isPending ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
              ) : (
                <Save className="size-3.5" aria-hidden />
              )}
              Lưu cấu hình
            </Button>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <Textarea
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setParseError(null);
            }}
            spellCheck={false}
            className="min-h-[560px] font-mono text-xs leading-5"
            aria-label="JSON cấu hình runtime"
          />
          {parseError ? (
            <p className="text-destructive text-xs" role="alert">
              {parseError}
            </p>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}

/** Trang cấu hình runtime: đọc JSON từ `/config`, sửa rồi PUT lại. */
export function ConfigClient() {
  const config = useAdminConfig();

  if (config.isLoading) {
    return <Skeleton className="h-[640px] w-full" />;
  }
  if (config.isError || !config.data) {
    return (
      <ErrorState
        title="Không thể tải cấu hình"
        description="Vui lòng kiểm tra kết nối tới FastAPI và thử lại."
        onRetry={() => void config.refetch()}
      />
    );
  }

  return (
    <ConfigEditor
      key={config.dataUpdatedAt}
      initialConfig={config.data}
    />
  );
}
