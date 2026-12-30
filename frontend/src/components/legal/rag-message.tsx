'use client';

import { useState } from 'react';
import { Bot, Check, Copy, User as UserIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import dateTimeUtils from '@/shared/utils/formatting';
import type { RagCitation, RagMessage as RagMessageData } from '@/shared/types/qa.types';
import { QaAnswerPanels } from './qa-answer-panels';
import { QaFeedbackControls } from './qa-feedback';
import { CitationSheet, InlineCitationText } from './rag-citation';
import { RagCitationList } from './rag-citation-list';

/** Đọc latency từ `metadata` denormalized trong DB (usage nằm trong metadata). */
function readLatencyMs(metadata: Record<string, unknown> | null): number | null {
  if (!metadata) return null;

  const direct = metadata.latencyMs;
  if (typeof direct === 'number' && Number.isFinite(direct)) return direct;

  const usage = metadata.usage;
  if (typeof usage === 'object' && usage !== null && !Array.isArray(usage)) {
    const value = (usage as Record<string, unknown>).latencyMs;
    if (typeof value === 'number' && Number.isFinite(value)) return value;
  }

  return null;
}

/** Một tin nhắn RAG: user hoặc assistant kèm inline marker + card citations. */
export function RagMessageItem({
  message,
  runCode,
}: {
  message: RagMessageData;
  runCode?: string | null;
}) {
  const [activeCitation, setActiveCitation] = useState<RagCitation | null>(null);
  const [copied, setCopied] = useState(false);
  const isAssistant = message.sender === 'assistant';
  const citations = message.citations ?? [];
  const latencyMs = isAssistant ? readLatencyMs(message.metadata) : null;

  const handleCopy = async () => {
    const citationLines = citations.map(
      (citation) =>
        `[${citation.citationId}] ${citation.citation}${citation.documentName ? ` — ${citation.documentName}` : ''}`,
    );
    const text =
      citationLines.length > 0
        ? `${message.content}\n\nNguồn trích dẫn:\n${citationLines.join('\n')}`
        : message.content;

    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className={cn('flex w-full gap-3', isAssistant ? 'justify-start' : 'justify-end')}>
      {isAssistant ? (
        <div className="bg-primary/10 text-primary flex size-8 shrink-0 items-center justify-center rounded-full">
          <Bot className="size-4" aria-hidden />
        </div>
      ) : null}

      <div className={cn('flex min-w-0 max-w-[85%] flex-col gap-2', !isAssistant && 'items-end')}>
        <div
          className={cn(
            'rounded-2xl border px-4 py-2.5 text-sm leading-relaxed',
            isAssistant
              ? 'bg-card text-card-foreground rounded-tl-sm'
              : 'bg-primary text-primary-foreground border-primary rounded-tr-sm',
          )}
        >
          {isAssistant ? (
            <InlineCitationText
              text={message.content}
              citations={citations}
              onSelect={setActiveCitation}
            />
          ) : (
            <p className="whitespace-pre-line">{message.content}</p>
          )}
        </div>

        {isAssistant && citations.length > 0 ? (
          <RagCitationList citations={citations} onSelect={setActiveCitation} />
        ) : null}

        {isAssistant ? (
          <QaAnswerPanels
            message={message}
            runCode={runCode}
            onSelectCitation={setActiveCitation}
          />
        ) : null}

        <div className="text-muted-foreground flex flex-wrap items-center gap-2 px-1 text-[11px]">
          <span>{isAssistant ? 'Trợ lý Legal AI' : 'Bạn'}</span>
          {message.createdAt ? (
            <>
              <span aria-hidden>•</span>
              <time dateTime={message.createdAt}>
                {dateTimeUtils.formatDateTime(message.createdAt)}
              </time>
            </>
          ) : null}
          {latencyMs !== null ? (
            <>
              <span aria-hidden>•</span>
              <span>{(latencyMs / 1000).toFixed(2)}s</span>
            </>
          ) : null}
          {isAssistant ? (
            <Button
              type="button"
              variant="ghost"
              size="xs"
              className="text-muted-foreground ml-1 h-6 cursor-pointer px-1.5"
              onClick={() => void handleCopy()}
              aria-label="Copy câu trả lời và trích dẫn"
            >
              {copied ? (
                <Check className="size-3" aria-hidden />
              ) : (
                <Copy className="size-3" aria-hidden />
              )}
              {copied ? 'Đã copy' : 'Copy'}
            </Button>
          ) : null}
        </div>

        {isAssistant ? (
          <QaFeedbackControls
            key={`${message.id}-${message.feedback?.updatedAt ?? 'none'}`}
            messageId={message.id}
            feedback={message.feedback}
          />
        ) : null}
      </div>

      {!isAssistant ? (
        <div className="bg-secondary text-secondary-foreground flex size-8 shrink-0 items-center justify-center rounded-full">
          <UserIcon className="size-4" aria-hidden />
        </div>
      ) : null}

      <CitationSheet
        citation={activeCitation}
        open={activeCitation !== null}
        onOpenChange={(open) => {
          if (!open) setActiveCitation(null);
        }}
      />
    </div>
  );
}
