'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  BookOpenCheck,
  FlaskConical,
  Loader2,
  Scale,
  Send,
  Sparkles,
  Square,
} from 'lucide-react';
import { PageHeader } from '@/components/common/PageHeader';
import { CitationSheet } from '@/components/legal/rag-citation';
import { RagCitationList } from '@/components/legal/rag-citation-list';
import Spining from '@/components/loading/spining';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { streamQa } from '@/lib/qa-stream';
import type {
  QaMode,
  QaStreamEvent,
  QaStreamStepPayload,
  RagCitation,
} from '@/shared/types/qa.types';

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** Narrow mảng trích dẫn từ `step.data` (Record<string, unknown>) theo contract §3.4. */
function asCitations(value: unknown): RagCitation[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter(
      (item): item is RagCitation =>
        isRecord(item) &&
        typeof item.citationId === 'number' &&
        typeof item.nodeId === 'string' &&
        typeof item.citation === 'string' &&
        typeof item.content === 'string',
    )
    .map((item) => ({
      citationId: item.citationId,
      nodeId: item.nodeId,
      documentId: typeof item.documentId === 'string' ? item.documentId : '',
      documentName: typeof item.documentName === 'string' ? item.documentName : null,
      parentId: typeof item.parentId === 'string' ? item.parentId : null,
      title: typeof item.title === 'string' ? item.title : null,
      citation: item.citation,
      content: item.content,
    }));
}

/** Trang debug stream SSE — gọi `/ai/qa/stream`, không auth, không ghi DB. */
export function QaDebugClient() {
  const [mode, setMode] = useState<QaMode>('content');
  const [input, setInput] = useState('');
  const [streamMode, setStreamMode] = useState<QaMode | null>(null);
  const [answer, setAnswer] = useState('');
  const [steps, setSteps] = useState<QaStreamStepPayload[]>([]);
  const [citations, setCitations] = useState<RagCitation[]>([]);
  const [relevantLaws, setRelevantLaws] = useState<RagCitation[]>([]);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [selectedCitation, setSelectedCitation] = useState<RagCitation | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const handleEvent = (event: QaStreamEvent) => {
    switch (event.event) {
      case 'meta':
        setStreamMode(event.data.mode);
        break;
      case 'step':
        setSteps((prev) => [
          ...prev.filter((item) => item.step !== event.data.step),
          event.data,
        ]);
        if (event.data.step === 'retrieval') {
          setRelevantLaws(asCitations(event.data.data.relevantLaws));
        }
        break;
      case 'delta':
        setAnswer((prev) => prev + event.data.text);
        break;
      case 'done':
        setAnswer(event.data.answer);
        setCitations(asCitations(event.data.citations));
        setRelevantLaws(asCitations(event.data.relevantLaws));
        setLatencyMs(event.data.usage.latencyMs);
        break;
      case 'error':
        setError(event.data.message || `Lỗi pipeline: ${event.data.errorCode}`);
        break;
    }
  };

  const stopStream = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setIsStreaming(false);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const content = input.trim();
    if (!content || isStreaming) return;

    setError(null);
    setAnswer('');
    setSteps([]);
    setCitations([]);
    setRelevantLaws([]);
    setLatencyMs(null);
    setStreamMode(null);
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamQa({
        input: content,
        mode,
        signal: controller.signal,
        onEvent: handleEvent,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setError(err instanceof Error ? err.message : 'Không thể xử lý yêu cầu.');
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setIsStreaming(false);
      }
    }
  };

  return (
    <div className="animate-fade-in flex w-full flex-col gap-6 pb-10">
      <PageHeader
        title="Stream QA — Debug"
        description="Gọi trực tiếp /ai/qa/stream (SSE); không xác thực và không lưu database."
        actions={
          <Badge variant="outline" className="gap-1">
            <FlaskConical className="size-3" aria-hidden />
            Dev only
          </Badge>
        }
      />

      <Card>
        <CardContent className="space-y-4 p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <span className="text-muted-foreground shrink-0 text-sm font-medium">Chế độ</span>
            <Select value={mode} onValueChange={(value) => setMode(value as QaMode)}>
              <SelectTrigger
                className="w-full cursor-pointer sm:w-64"
                aria-label="Chọn chế độ stream"
              >
                <SelectValue placeholder="Chọn chế độ" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="content">Content QA — nội dung pháp lý</SelectItem>
                <SelectItem value="scenario">Scenario QA — tình huống</SelectItem>
              </SelectContent>
            </Select>
            {streamMode ? (
              <Badge variant="secondary">meta.mode = {streamMode}</Badge>
            ) : null}
          </div>

          <form onSubmit={handleSubmit} className="space-y-3">
            <Textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Nhập câu hỏi pháp luật..."
              className="min-h-24"
              disabled={isStreaming}
              aria-label="Câu hỏi pháp luật"
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" disabled={!input.trim() || isStreaming}>
                {isStreaming ? (
                  <Loader2 className="mr-2 size-4 animate-spin" aria-hidden />
                ) : (
                  <Send className="mr-2 size-4" aria-hidden />
                )}
                Gửi stream
              </Button>
              {isStreaming ? (
                <Button type="button" variant="outline" onClick={stopStream}>
                  <Square className="mr-2 size-4" aria-hidden />
                  Dừng
                </Button>
              ) : null}
            </div>
          </form>

          {error ? (
            <div
              role="alert"
              className="border-destructive/20 bg-destructive/10 text-destructive rounded-lg border p-3 text-sm"
            >
              {error}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {steps.length > 0 ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="text-primary size-4" aria-hidden />
              Tiến trình pipeline
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {steps.map((step) => (
              <Badge
                key={`${step.step}-${step.status}`}
                variant={step.status === 'completed' ? 'secondary' : 'outline'}
              >
                {step.step}: {step.status}
              </Badge>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <Card className="min-h-[16rem]">
        <CardHeader className="border-b pb-3">
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            <Scale className="text-primary size-4" aria-hidden />
            Câu trả lời
            {isStreaming ? (
              <span className="text-muted-foreground ml-1 flex items-center gap-1 text-xs font-normal">
                <Loader2 className="size-3 animate-spin" aria-hidden />
                đang stream
              </span>
            ) : null}
            {latencyMs !== null ? (
              <Badge variant="outline" className="ml-auto">
                {(latencyMs / 1000).toFixed(2)}s
              </Badge>
            ) : null}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4">
          {answer ? (
            <div className="text-sm leading-7 whitespace-pre-wrap">{answer}</div>
          ) : isStreaming ? (
            <Spining isLocalLoading />
          ) : (
            <p className="text-muted-foreground text-sm">
              Chưa có câu trả lời. Nhập câu hỏi và bấm gửi để bắt đầu stream.
            </p>
          )}
        </CardContent>
      </Card>

      {citations.length > 0 ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <BookOpenCheck className="text-primary size-4" aria-hidden />
              Trích dẫn từ event `done`
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4">
            <RagCitationList citations={citations} onSelect={setSelectedCitation} />
          </CardContent>
        </Card>
      ) : null}

      {relevantLaws.length > 0 ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Scale className="text-primary size-4" aria-hidden />
              Luật liên quan từ bước retrieval
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4">
            <RagCitationList citations={relevantLaws} onSelect={setSelectedCitation} />
          </CardContent>
        </Card>
      ) : null}

      <CitationSheet
        citation={selectedCitation}
        open={selectedCitation !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedCitation(null);
        }}
      />
    </div>
  );
}
