'use client';

import { BookOpenCheck } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import type { RagCitation } from '@/shared/types/qa.types';
import { CitationPreview } from './rag-citation';

interface RagCitationListProps {
  citations: RagCitation[];
  onSelect: (citation: RagCitation) => void;
  className?: string;
}

/** Danh sách card trích dẫn dạng paper/NotebookLM — mỗi card mở xem đầy đủ. */
export function RagCitationList({ citations, onSelect, className }: RagCitationListProps) {
  if (citations.length === 0) return null;

  return (
    <section
      aria-label="Nguồn trích dẫn pháp lý"
      className={cn('flex flex-col gap-2', className)}
    >
      <p className="text-muted-foreground flex items-center gap-2 text-xs font-semibold tracking-wide uppercase">
        <BookOpenCheck className="text-primary size-4" aria-hidden />
        Nguồn trích dẫn
        <Badge variant="secondary">{citations.length}</Badge>
      </p>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {citations.map((citation) => (
          <CitationPreview
            key={`${citation.citationId}-${citation.nodeId}`}
            citation={citation}
            className="block w-full"
          >
            <button
              type="button"
              onClick={() => onSelect(citation)}
              aria-label={`Mở trích dẫn ${citation.citationId}: ${citation.title || citation.citation}`}
              className="border-primary/40 hover:border-primary focus-visible:ring-ring w-full cursor-pointer rounded-lg rounded-tl-none border border-l-4 bg-card p-3 text-left transition-all hover:shadow-sm focus-visible:ring-2 focus-visible:outline-none"
            >
              <div className="flex items-start gap-2">
                <span className="bg-primary/10 text-primary flex size-6 shrink-0 items-center justify-center rounded text-xs font-bold">
                  [{citation.citationId}]
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {citation.title || citation.citation || 'Trích dẫn pháp lý'}
                  </p>
                  {citation.documentName ? (
                    <p className="text-muted-foreground truncate text-xs">{citation.documentName}</p>
                  ) : null}
                </div>
              </div>
              <p className="text-muted-foreground mt-2 line-clamp-2 text-xs leading-5 whitespace-pre-line">
                {citation.content}
              </p>
              <p className="text-muted-foreground mt-2 truncate font-mono text-[11px]">
                {citation.nodeId}
              </p>
            </button>
          </CitationPreview>
        ))}
      </div>
    </section>
  );
}
