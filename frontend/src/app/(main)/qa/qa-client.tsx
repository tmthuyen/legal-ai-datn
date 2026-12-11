'use client';

import Link from 'next/link';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { BookOpenCheck, Loader2, Scale, Send, Sparkles, Square } from 'lucide-react';
import { PageHeader } from '@/components/common/PageHeader';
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
import Spining from '@/components/loading/spining';
import { StepEventData, streamQaTest, type QaEventData, type QaMode } from '@/lib/qa-stream';
import { useAuthStore } from '@/stores/auth.store';
import { LegalCitationList, RelevantLawList } from '@/components/legal/legal-citation';

const SUGGESTED_QUESTIONS = [
  'Người 14 tuổi gây thiệt hại thì ai phải bồi thường?',
  'Giao dịch dân sự có hiệu lực khi nào?',
  'Chủ sở hữu nguồn nguy hiểm cao độ có trách nhiệm gì?',
];

function getString(data: QaEventData, key: string): string {
  const value = data[key];
  return typeof value === 'string' ? value : '';
}

function getStepName(data: QaEventData): string {
  return getString(data, 'step');
}

function getStepStatus(data: QaEventData): string {
  return getString(data, 'status');
}

function asCitationList(value: unknown): QaEventData[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is QaEventData => typeof item === 'object' && item !== null);
}

function toRelevantLaws(data: unknown) {
  if (!Array.isArray(data)) return [];
  return data.map((item) => {
    return {
      citationId: item?.citation_id ?? 0,
      nodeId: item?.node_id ?? '',
      documentId: item?.document_id ?? '',
      documentName: item?.document_name ?? '',
      parentId: item?.parent_id ?? '',
      title: item?.title ?? '',
      citation: item?.citation ?? '',
      content: item?.content ?? '',
      rank: item?.rank ?? 0,
    };
  });

  /**
   *  "citation_id": 1,
      "node_id": "HIEN_PHAP_2013_D1",
      "title": null,
      "citation": "Điều 1 Chương I của Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013",
      "content": "Nước Cộng hòa xã hội chủ nghĩa Việt Nam là một nước độc lập, có chủ quyền, thống nhất và toàn vẹn lãnh thổ, bao gồm đất liền, hải đảo, vùng biển và vùng trời.",
      "document_id": "HIEN_PHAP_2013",
      "document_name": null,
      "parent_id": "HIEN_PHAP_2013_CH1",
      "rank": 1
   */
}

export const StepNameConstants = {
  RETRIEVAL: 'retrieval',
  FACT_EXTRACTION: 'fact_extraction',
  VERIFICATION: 'verification',
} as const;

const isStepEvent = (data: unknown): data is StepEventData =>
  typeof data === 'object' &&
  data !== null &&
  typeof (data as { step?: unknown }).step === 'string';

export function QaClient() {
  const accessToken = useAuthStore((state) => state.accessToken);
  const authLoading = useAuthStore((state) => state.isLoading);

  const [mode, setMode] = useState<QaMode>('content');
  const [input, setInput] = useState('');
  const [answer, setAnswer] = useState('');
  const [steps, setSteps] = useState<QaEventData[]>([]);
  const [relevantLaws, setRelevantLaws] = useState<any[]>([]);
  const [citations, setCitations] = useState<QaEventData[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const handleEvent = (event: string, data: QaEventData) => {
    if (event === 'step' && isStepEvent(data)) {
      const stepName = getStepName(data);
      if (!stepName) return;
      setSteps((prev) => [...prev.filter((item) => getStepName(item) !== stepName), data]);

      if (data.step === StepNameConstants.RETRIEVAL) {
        const laws = Array.isArray(data.data?.relevant_laws) ? data.data.relevant_laws : [];
        setRelevantLaws(toRelevantLaws(laws));

        // console.log('QA event retrieval:', data);
      }

      // console.log('QA event step:', stepName, data);
      return;
    }

    if (event === 'delta') {
      const text = getString(data, 'text');
      if (text) setAnswer((prev) => prev + text);
      return;
    }

    if (event === 'done') {
      const finalAnswer = getString(data, 'answer');
      if (finalAnswer) setAnswer(finalAnswer);
      setCitations(asCitationList(data.citations));
      return;
    }

    if (event === 'error') {
      setError(getString(data, 'message') || 'Không thể xử lý yêu cầu.');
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
    if (!accessToken) {
      setError('Bạn cần đăng nhập để sử dụng tính năng này.');
      return;
    }

    setError(null);
    setAnswer('');
    setCitations([]);
    setRelevantLaws([]);
    setSteps([]);
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamQaTest({
        input: content,
        mode,
        accessToken,
        signal: controller.signal,
        onEvent: handleEvent,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      setError(err instanceof Error ? err.message : 'Không thể xử lý yêu cầu.');
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setIsStreaming(false);
      }
    }
  };

  if (authLoading) {
    return <Spining isLocalLoading />;
  }

  if (!accessToken) {
    return (
      <div className="animate-fade-in flex w-full flex-col gap-6 pb-10">
        <PageHeader title="Hỏi đáp RAG" description="Đăng nhập để thử luồng RAG streaming." />
        <Card>
          <CardContent className="flex flex-col items-start gap-4 p-6">
            <p className="text-muted-foreground text-sm">Vui lòng đăng nhập</p>
            <Button asChild>
              <Link href="/auth/login?return-page=%2Fqa">Đăng nhập</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="animate-fade-in flex w-full flex-col gap-6 pb-10">
      <PageHeader
        title="Hỏi đáp pháp lý"
        description="Hỏi đáp pháp lý dựa trên nội dung/tình huống"
      />

      <Card>
        <CardContent className="space-y-4 p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <span className="text-muted-foreground shrink-0 text-sm font-medium">Chế độ</span>
            <Select value={mode} onValueChange={(value) => setMode(value as QaMode)}>
              <SelectTrigger
                className="w-full cursor-pointer sm:w-64"
                aria-label="Chọn chế độ hỏi đáp"
              >
                <SelectValue placeholder="Chọn chế độ" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="content">Content QA — hỏi nội dung pháp lý</SelectItem>
                <SelectItem value="scenario">Scenario QA — hỏi tình huống</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3">
            <Textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Nhập câu hỏi pháp luật..."
              className="min-h-28"
              disabled={isStreaming}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" disabled={!input.trim() || isStreaming}>
                {isStreaming ? (
                  <Loader2 className="mr-2 size-4 animate-spin" aria-hidden />
                ) : (
                  <Send className="mr-2 size-4" aria-hidden />
                )}
                Gửi câu hỏi
              </Button>
              {isStreaming ? (
                <Button type="button" variant="outline" onClick={stopStream}>
                  <Square className="mr-2 size-4" aria-hidden />
                  Dừng
                </Button>
              ) : null}
            </div>
          </form>

          {!isStreaming && !answer ? (
            <div className="flex flex-wrap gap-2">
              {SUGGESTED_QUESTIONS.map((question) => (
                <button
                  key={question}
                  type="button"
                  onClick={() => setInput(question)}
                  className="bg-muted/60 hover:bg-muted cursor-pointer rounded-full border px-3 py-1 text-xs transition-colors"
                >
                  {question}
                </button>
              ))}
            </div>
          ) : null}

          {error ? (
            <div className="border-destructive/20 bg-destructive/10 text-destructive rounded-lg border p-3 text-sm">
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
              Tiến trình RAG
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {steps.map((step) => (
              <Badge
                key={`${getStepName(step)}-${getStepStatus(step)}`}
                variant={getStepStatus(step) === 'completed' ? 'secondary' : 'outline'}
              >
                {getStepName(step)}: {getStepStatus(step)}
              </Badge>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <Card className="min-h-[18rem]">
        <CardHeader className="border-b pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <Scale className="text-primary size-4" aria-hidden />
            Luật liên quan
            {relevantLaws.length > 0 ? (
              <Badge variant="secondary" className="ml-2">
                {relevantLaws.length}
              </Badge>
            ) : null}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4">
          <div className="w-full">
            <p className="text-muted-foreground mb-1 flex items-center gap-2 text-xs font-medium">
              Điều luật liên quan
              <Badge variant="secondary">{relevantLaws.length}</Badge>
            </p>
            <RelevantLawList laws={relevantLaws} />
          </div>
        </CardContent>
      </Card>
      <Card className="min-h-[18rem]">
        <CardHeader className="border-b pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <Scale className="text-primary size-4" aria-hidden />
            Câu trả lời
            {isStreaming ? (
              <span className="text-muted-foreground ml-2 flex items-center gap-1 text-xs font-normal">
                <Loader2 className="size-3 animate-spin" aria-hidden />
                đang stream
              </span>
            ) : null}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4">
          {answer ? (
            <div className="text-sm leading-7 whitespace-pre-wrap">{answer}</div>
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
              Trích dẫn được sử dụng
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {citations.map((citation, index) => {
              const citationText = getString(citation, 'citation');
              const content = getString(citation, 'content');
              const nodeId = getString(citation, 'node_id');

              return (
                <div key={`${nodeId}-${index}`} className="bg-muted/40 rounded-lg border p-3">
                  <div className="font-medium">
                    {citationText || nodeId || `Trích dẫn ${index + 1}`}
                  </div>
                  {content ? (
                    <p className="text-muted-foreground mt-1 text-xs leading-6 whitespace-pre-wrap">
                      {content}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
