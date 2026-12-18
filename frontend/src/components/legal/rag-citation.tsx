'use client';

import { useState, type ReactNode } from 'react';
import { BookOpenText } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover';
import { Separator } from '@/components/ui/separator';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { cn } from '@/lib/utils';
import type { RagCitation } from '@/shared/types/qa.types';

interface MetaRowProps {
  label: string;
  value: string | null;
  mono?: boolean;
}

function MetaRow({ label, value, mono = false }: MetaRowProps) {
  if (!value) return null;
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-muted-foreground text-[11px] font-medium">{label}</span>
      <span className={cn('text-xs break-all', mono && 'font-mono')}>{value}</span>
    </div>
  );
}

/** Nội dung xem trước khi hover marker/card — tiêu đề + đoạn content ngắn gọn. */
function CitationPreviewBody({ citation }: { citation: RagCitation }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <Badge variant="secondary">[{citation.citationId}]</Badge>
        {citation.documentName ? (
          <span className="text-muted-foreground truncate text-xs">{citation.documentName}</span>
        ) : null}
      </div>
      <p className="text-sm leading-snug font-medium">
        {citation.title || citation.citation || 'Trích dẫn pháp lý'}
      </p>
      <p className="text-muted-foreground line-clamp-3 text-xs leading-5 whitespace-pre-line">
        {citation.content}
      </p>
      <p className="text-muted-foreground truncate font-mono text-[11px]">{citation.nodeId}</p>
    </div>
  );
}

interface CitationPreviewProps {
  citation: RagCitation;
  children: ReactNode;
  /** Class của wrapper — giữ layout cho marker inline lẫn card. */
  className?: string;
  side?: 'top' | 'bottom' | 'left' | 'right';
}

/** Bọc marker/card bằng popover xem trước; mở khi hover hoặc focus bàn phím. */
export function CitationPreview({
  citation,
  children,
  className,
  side = 'top',
}: CitationPreviewProps) {
  const [open, setOpen] = useState(false);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <div
          className={cn('inline-flex', className)}
          onMouseEnter={() => setOpen(true)}
          onMouseLeave={() => setOpen(false)}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
        >
          {children}
        </div>
      </PopoverAnchor>
      <PopoverContent
        side={side}
        align="start"
        className="w-80"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
      >
        <CitationPreviewBody citation={citation} />
      </PopoverContent>
    </Popover>
  );
}

/** Xem đầy đủ một trích dẫn trong sheet bên phải (full content + node metadata). */
export function CitationSheet({
  citation,
  open,
  onOpenChange,
}: {
  citation: RagCitation | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="bg-popover w-full overflow-y-auto sm:max-w-lg">
        {citation ? (
          <div className="flex flex-col gap-5 p-4">
            <SheetHeader className="p-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="default" className="px-2 py-1 text-xs font-semibold">
                  [{citation.citationId}]
                </Badge>
                {citation.documentName ? (
                  <Badge variant="outline">{citation.documentName}</Badge>
                ) : null}
              </div>
              <SheetTitle className="text-lg leading-snug">
                {citation.title || citation.citation || `Trích dẫn ${citation.citationId}`}
              </SheetTitle>
              <SheetDescription>
                {citation.citation || 'Nội dung trích dẫn pháp lý'}
              </SheetDescription>
            </SheetHeader>
            <Separator />
            <div className="flex flex-col gap-2">
              <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
                Nội dung điều luật
              </p>
              <p className="text-sm leading-7 whitespace-pre-line">{citation.content}</p>
            </div>
            <Separator />
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <MetaRow label="Mã văn bản" value={citation.documentId} mono />
              <MetaRow label="Tên văn bản" value={citation.documentName} />
              <MetaRow label="Mã node" value={citation.nodeId} mono />
              <MetaRow label="Node cha" value={citation.parentId} mono />
            </div>
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}

/** Render answer với marker `[n]` clickable/hoverable, khớp theo `citationId`. */
export function InlineCitationText({
  text,
  citations,
  onSelect,
}: {
  text: string;
  citations: RagCitation[];
  onSelect: (citation: RagCitation) => void;
}) {
  const byId = new Map(citations.map((citation) => [citation.citationId, citation]));
  const markerRegex = /\[(\d+)\]/g;
  const parts: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = markerRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }

    const citationId = Number(match[1]);
    const citation = byId.get(citationId);
    const key = `citation-${match.index}`;

    if (citation) {
      parts.push(
        <CitationPreview key={key} citation={citation}>
          <button
            type="button"
            onClick={() => onSelect(citation)}
            aria-label={`Xem trích dẫn ${citationId}: ${citation.title || citation.citation}`}
            className="bg-primary/10 text-primary hover:bg-primary/20 focus-visible:ring-ring inline-flex cursor-pointer items-center gap-0.5 rounded px-1 py-0.5 align-baseline text-xs font-semibold transition-colors focus-visible:ring-2 focus-visible:outline-none"
          >
            <BookOpenText className="size-3" aria-hidden />
            {match[0]}
          </button>
        </CitationPreview>
      );
    } else {
      parts.push(
        <span
          key={key}
          title="Không tìm thấy trích dẫn tương ứng"
          aria-label={`Trích dẫn ${citationId} không khớp`}
          className="text-muted-foreground"
        >
          {match[0]}
        </span>
      );
    }

    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return <div className="text-sm leading-7 whitespace-pre-wrap">{parts}</div>;
}
