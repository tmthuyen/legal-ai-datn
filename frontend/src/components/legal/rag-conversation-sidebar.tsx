'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';
import {
  FlaskConical,
  Loader2,
  MessageSquarePlus,
  MessagesSquare,
  MoreVertical,
  Pencil,
  Trash2,
} from 'lucide-react';
import { DataPagination } from '@/components/common/DataPagination';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { parseAxiosError } from '@/lib/axiosClient';
import { cn } from '@/lib/utils';
import type { Pagination } from '@/shared/types/api.types';
import type { RagConversation } from '@/shared/types/qa.types';
import dateTimeUtils from '@/shared/utils/formatting';

interface RagConversationSidebarProps {
  conversations: RagConversation[];
  selectedId: string | null;
  onSelect: (conversation: RagConversation) => void;
  onDelete: (conversation: RagConversation) => void;
  onRename: (conversation: RagConversation, title: string) => Promise<void>;
  onNew: () => void;
  isLoading: boolean;
  isError: boolean;
  isFetching: boolean;
  onRetry: () => void;
  pagination: Pagination | null;
  page: number;
  onPageChange: (page: number) => void;
  creating?: boolean;
  className?: string;
}

/** Nhãn hiển thị cho mode theo contract (`content` | `scenario`). */
const MODE_LABELS: Record<RagConversation['mode'], string> = {
  content: 'Nội dung',
  scenario: 'Tình huống',
};

/** Sidebar quản lý hội thoại: chọn, tạo mới, đổi tên, xóa và phân trang lịch sử RAG. */
export function RagConversationSidebar({
  conversations,
  selectedId,
  onSelect,
  onDelete,
  onRename,
  onNew,
  isLoading,
  isError,
  isFetching,
  onRetry,
  pagination,
  page,
  onPageChange,
  creating = false,
  className,
}: RagConversationSidebarProps) {
  const [renameTarget, setRenameTarget] = useState<RagConversation | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);
  const [isRenaming, setIsRenaming] = useState(false);

  const openRename = (conversation: RagConversation) => {
    setRenameTarget(conversation);
    setRenameValue(conversation.title);
    setRenameError(null);
  };

  const closeRename = () => {
    if (isRenaming) return;
    setRenameTarget(null);
    setRenameValue('');
    setRenameError(null);
  };

  const handleRenameSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!renameTarget) return;

    const nextTitle = renameValue.trim();
    if (nextTitle.length < 1 || nextTitle.length > 255) {
      setRenameError('Tên hội thoại phải từ 1 đến 255 ký tự.');
      return;
    }

    setIsRenaming(true);
    setRenameError(null);
    try {
      await onRename(renameTarget, nextTitle);
      setRenameTarget(null);
      setRenameValue('');
    } catch (error) {
      setRenameError(parseAxiosError(error).message || 'Không thể đổi tên cuộc trò chuyện.');
    } finally {
      setIsRenaming(false);
    }
  };

  return (
    <div className={cn('flex h-full flex-col gap-3', className)}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Hội thoại của bạn</h2>
        <Button size="sm" onClick={onNew} disabled={creating}>
          {creating ? (
            <Loader2 className="mr-1 size-4 animate-spin" aria-hidden />
          ) : (
            <MessageSquarePlus className="mr-1 size-4" aria-hidden />
          )}
          Mới
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto pr-1">
        {isLoading ? (
          <div className="flex flex-col gap-2">
            {[0, 1, 2, 3].map((index) => (
              <Skeleton key={index} className="h-20 w-full" />
            ))}
          </div>
        ) : isError ? (
          <ErrorState
            title="Không thể tải hội thoại"
            description="Vui lòng kiểm tra kết nối và thử lại."
            onRetry={onRetry}
            className="p-6"
          />
        ) : conversations.length === 0 ? (
          <EmptyState
            icon={MessagesSquare}
            title="Chưa có hội thoại"
            description="Tạo hội thoại mới hoặc gửi câu hỏi để bắt đầu."
            action={
              <Button size="sm" onClick={onNew} disabled={creating}>
                <MessageSquarePlus className="mr-1 size-4" aria-hidden />
                Tạo hội thoại
              </Button>
            }
            className="p-6"
          />
        ) : (
          <ul className="flex flex-col gap-2">
            {conversations.map((conversation) => (
              <li key={conversation.id}>
                <Card
                  role="button"
                  tabIndex={0}
                  aria-current={selectedId === conversation.id ? 'true' : undefined}
                  onClick={() => onSelect(conversation)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      onSelect(conversation);
                    }
                  }}
                  className={cn(
                    'cursor-pointer gap-0 py-0 transition-colors',
                    selectedId === conversation.id
                      ? 'border-primary ring-primary/30 ring-2'
                      : 'hover:bg-accent/50'
                  )}
                >
                  <CardContent className="flex items-start gap-2 px-3 py-3">
                    <MessagesSquare className="text-primary mt-0.5 size-4 shrink-0" aria-hidden />
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                      <p className="truncate text-sm font-medium">{conversation.title}</p>
                      <div className="flex flex-wrap items-center gap-1">
                        <Badge variant="secondary" className="text-[10px]">
                          {MODE_LABELS[conversation.mode]}
                        </Badge>
                        <span className="text-muted-foreground text-[11px]">
                          {dateTimeUtils.formatDateTime(conversation.updatedAt)}
                        </span>
                      </div>
                    </div>

                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`Tùy chọn hội thoại ${conversation.title}`}
                          className="text-muted-foreground size-8 shrink-0"
                          onClick={(event) => event.stopPropagation()}
                          onKeyDown={(event) => event.stopPropagation()}
                        >
                          <MoreVertical className="size-4" aria-hidden />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" onClick={(event) => event.stopPropagation()}>
                        <DropdownMenuItem
                          onSelect={(event) => {
                            event.preventDefault();
                            openRename(conversation);
                          }}
                        >
                          <Pencil className="size-4" aria-hidden />
                          Đổi tên
                        </DropdownMenuItem>
                        <DropdownMenuItem
                          variant="destructive"
                          onSelect={(event) => {
                            event.preventDefault();
                            onDelete(conversation);
                          }}
                        >
                          <Trash2 className="size-4" aria-hidden />
                          Xóa
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
        )}

        {pagination ? (
          <DataPagination
            page={page}
            totalPages={pagination.totalPages}
            total={pagination.total}
            onPageChange={onPageChange}
            disabled={isFetching}
            ariaLabel="Phân trang hội thoại hỏi đáp"
            className="mt-4"
          />
        ) : null}
      </div>

      <p className="text-muted-foreground border-t pt-3 text-[11px]">
        <Link
          href="/qa-debug"
          className="hover:text-foreground inline-flex cursor-pointer items-center gap-1 underline-offset-2 hover:underline"
        >
          <FlaskConical className="size-3" aria-hidden />
          Stream debug (dành cho dev)
        </Link>
      </p>

      <Dialog
        open={renameTarget !== null}
        onOpenChange={(open) => {
          if (!open) closeRename();
        }}
      >
        <DialogContent className="bg-popover border-2 shadow-lg sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Đổi tên hội thoại</DialogTitle>
            <DialogDescription>
              Nhập tên mới cho hội thoại. Tên sẽ được cắt khoảng trắng đầu/cuối.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRenameSubmit} className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">
              <Input
                value={renameValue}
                onChange={(event) => {
                  setRenameValue(event.target.value);
                  if (renameError) setRenameError(null);
                }}
                placeholder="Tên hội thoại"
                aria-label="Tên hội thoại"
                maxLength={255}
                disabled={isRenaming}
                autoFocus
              />
              {renameError ? (
                <p role="alert" className="text-destructive text-sm">
                  {renameError}
                </p>
              ) : null}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={closeRename} disabled={isRenaming}>
                Hủy
              </Button>
              <Button type="submit" disabled={isRenaming}>
                {isRenaming ? <Loader2 className="mr-2 size-4 animate-spin" aria-hidden /> : null}
                Lưu
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
