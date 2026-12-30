'use client';

import { useState } from 'react';
import { Loader2, ThumbsDown, ThumbsUp } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import {
  useDeleteQaFeedback,
  useUpsertQaFeedback,
} from '@/hooks/tankstack/useQaHistory';
import { cn } from '@/lib/utils';
import type {
  QaFeedback,
  QaFeedbackReason,
  QaFeedbackRating,
} from '@/shared/types/qa.types';

const FEEDBACK_REASONS: Array<{ value: QaFeedbackReason; label: string }> = [
  { value: 'sai_can_cu', label: 'Sai căn cứ pháp lý' },
  { value: 'thieu_du_kien', label: 'Thiếu dữ kiện' },
  { value: 'ket_luan_sai', label: 'Kết luận sai' },
  { value: 'khong_lien_quan', label: 'Không liên quan' },
  { value: 'khac', label: 'Khác' },
];

/** Cụm nút 👍/👎 và form lý do cho một câu trả lời assistant. */
export function QaFeedbackControls({
  messageId,
  feedback,
}: {
  messageId: string;
  feedback?: QaFeedback | null;
}) {
  const [current, setCurrent] = useState<QaFeedback | null>(feedback ?? null);
  const [formOpen, setFormOpen] = useState(false);
  const [reason, setReason] = useState<QaFeedbackReason | 'none'>(
    feedback?.reason ?? 'none',
  );
  const [comment, setComment] = useState(feedback?.comment ?? '');
  const upsertMutation = useUpsertQaFeedback();
  const deleteMutation = useDeleteQaFeedback();
  const isPending = upsertMutation.isPending || deleteMutation.isPending;

  const submitUp = () => {
    if (current?.rating === 'up') {
      deleteMutation.mutate(messageId, {
        onSuccess: () => setCurrent(null),
      });
      return;
    }
    setFormOpen(false);
    upsertMutation.mutate(
      { messageId, payload: { rating: 'up', reason: null, comment: null } },
      { onSuccess: (response) => setCurrent(response.result ?? null) },
    );
  };

  const handleDownClick = () => {
    if (current?.rating === 'down') {
      deleteMutation.mutate(messageId, {
        onSuccess: () => {
          setCurrent(null);
          setFormOpen(false);
          setReason('none');
          setComment('');
        },
      });
      return;
    }
    setReason(current?.reason ?? 'none');
    setComment(current?.comment ?? '');
    setFormOpen(true);
  };

  const submitDown = () => {
    upsertMutation.mutate(
      {
        messageId,
        payload: {
          rating: 'down',
          reason: reason === 'none' ? null : reason,
          comment: comment.trim() || null,
        },
      },
      {
        onSuccess: (response) => {
          setCurrent(response.result ?? null);
          setFormOpen(false);
        },
      },
    );
  };

  const selectFeedback = (rating: QaFeedbackRating) =>
    current?.rating === rating ? 'text-primary bg-primary/10' : '';

  return (
    <div className="flex flex-col gap-2">
      <div
        className="flex items-center gap-1"
        role="group"
        aria-label="Đánh giá câu trả lời"
      >
        <Button
          type="button"
          variant="ghost"
          size="xs"
          className={cn(
            'text-muted-foreground h-6 cursor-pointer px-1.5',
            selectFeedback('up'),
          )}
          onClick={submitUp}
          disabled={isPending}
          aria-label="Hữu ích"
          aria-pressed={current?.rating === 'up'}
        >
          {upsertMutation.isPending && current?.rating !== 'down' ? (
            <Loader2 className="size-3 animate-spin" aria-hidden />
          ) : (
            <ThumbsUp className="size-3" aria-hidden />
          )}
          Hữu ích
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          className={cn(
            'text-muted-foreground h-6 cursor-pointer px-1.5',
            selectFeedback('down'),
          )}
          onClick={handleDownClick}
          disabled={isPending}
          aria-label="Chưa tốt"
          aria-pressed={current?.rating === 'down'}
        >
          <ThumbsDown className="size-3" aria-hidden />
          Chưa tốt
        </Button>
      </div>

      {formOpen ? (
        <div className="bg-muted/30 flex max-w-md flex-col gap-2 rounded-lg border p-3">
          <label className="text-muted-foreground text-xs font-medium" htmlFor={`reason-${messageId}`}>
            Lý do (không bắt buộc)
          </label>
          <Select
            value={reason}
            onValueChange={(value) => setReason(value as QaFeedbackReason | 'none')}
          >
            <SelectTrigger id={`reason-${messageId}`} size="sm" className="w-full">
              <SelectValue placeholder="Chọn lý do" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">Không chọn lý do</SelectItem>
              {FEEDBACK_REASONS.map((item) => (
                <SelectItem key={item.value} value={item.value}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <label className="text-muted-foreground text-xs font-medium" htmlFor={`comment-${messageId}`}>
            Góp ý thêm
          </label>
          <Textarea
            id={`comment-${messageId}`}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder="Mô tả ngắn vấn đề của câu trả lời..."
            maxLength={1000}
            rows={2}
            className="min-h-16 text-sm"
          />
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Button
              type="button"
              variant="ghost"
              size="xs"
              onClick={() => setFormOpen(false)}
              disabled={isPending}
            >
              Hủy
            </Button>
            <Button
              type="button"
              size="xs"
              onClick={submitDown}
              disabled={isPending}
            >
              {upsertMutation.isPending ? (
                <Loader2 className="size-3 animate-spin" aria-hidden />
              ) : null}
              Lưu đánh giá
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
