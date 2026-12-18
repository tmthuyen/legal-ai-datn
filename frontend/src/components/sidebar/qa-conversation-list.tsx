'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Loader2, MessageSquarePlus, MessagesSquare, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { Button } from '@/components/ui/button';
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
import {
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from '@/components/ui/sidebar';
import { Skeleton } from '@/components/ui/skeleton';
import {
  useCreateQaConversation,
  useDeleteQaConversation,
  useQaConversations,
  useRenameQaConversation,
} from '@/hooks/tankstack/useQaHistory';
import { parseAxiosError } from '@/lib/axiosClient';
import { useAuthStore } from '@/stores/auth.store';
import type { RagConversation } from '@/shared/types/qa.types';

/** Danh sách hội thoại hiển thị trong sidebar chính; click row điều hướng tới `/qa/:id`. */
export function QaConversationList() {
  const user = useAuthStore((state) => state.user);
  const accessToken = useAuthStore((state) => state.accessToken);
  const pathname = usePathname();
  const router = useRouter();
  const { isMobile, setOpenMobile } = useSidebar();

  const [renameTarget, setRenameTarget] = useState<RagConversation | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);
  const [isRenaming, setIsRenaming] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<RagConversation | null>(null);

  const conversationsQuery = useQaConversations({
    page: 1,
    limit: 20,
    enabled: !!user && !!accessToken,
  });
  const createMutation = useCreateQaConversation();
  const renameMutation = useRenameQaConversation();
  const deleteMutation = useDeleteQaConversation();

  if (!user) return null;

  const conversations = conversationsQuery.data?.items ?? [];
  const activeId = pathname.startsWith('/qa/') ? pathname.split('/')[2] : null;

  const closeMobileSidebar = () => {
    if (isMobile) setOpenMobile(false);
  };

  const handleCreate = async () => {
    if (createMutation.isPending) return;
    try {
      const response = await createMutation.mutateAsync({});
      const conversation = response.result;
      if (!conversation) return;
      closeMobileSidebar();
      router.push(`/qa/${conversation.id}`);
    } catch {
      // Mutation đã hiển thị toast lỗi.
    }
  };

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
      await renameMutation.mutateAsync({
        conversationId: renameTarget.id,
        payload: { title: nextTitle },
      });
      setRenameTarget(null);
      setRenameValue('');
    } catch (error) {
      setRenameError(parseAxiosError(error).message || 'Không thể đổi tên cuộc trò chuyện.');
    } finally {
      setIsRenaming(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    const deletedId = deleteTarget.id;
    try {
      await deleteMutation.mutateAsync(deletedId);
      if (activeId === deletedId) {
        closeMobileSidebar();
        router.push('/qa');
      }
    } catch {
      // Mutation đã hiển thị toast lỗi.
    } finally {
      setDeleteTarget(null);
    }
  };

  return (
    <>
      <SidebarGroup className="group-data-[collapsible=icon]:hidden">
        <SidebarGroupLabel>Hội thoại</SidebarGroupLabel>
        <SidebarGroupContent className="flex flex-col gap-2">
          <div className="px-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="w-full justify-start"
              onClick={() => void handleCreate()}
              disabled={createMutation.isPending}
            >
              {createMutation.isPending ? (
                <Loader2 className="size-4 animate-spin" aria-hidden />
              ) : (
                <MessageSquarePlus className="size-4" aria-hidden />
              )}
              Cuộc trò chuyện mới
            </Button>
          </div>

          {conversationsQuery.isLoading ? (
            <div className="flex flex-col gap-1 px-1">
              {[0, 1, 2].map((index) => (
                <Skeleton key={index} className="h-8 w-full" />
              ))}
            </div>
          ) : conversationsQuery.isError ? (
            <div className="px-2 py-1">
              <p className="text-muted-foreground text-xs">Không thể tải hội thoại.</p>
              <Button
                type="button"
                size="sm"
                variant="link"
                className="h-auto px-0 text-xs"
                onClick={() => void conversationsQuery.refetch()}
              >
                Thử lại
              </Button>
            </div>
          ) : conversations.length === 0 ? (
            <p className="text-muted-foreground px-2 py-1 text-xs">Chưa có hội thoại nào.</p>
          ) : (
            <SidebarMenu>
              {conversations.map((conversation) => (
                <SidebarMenuItem key={conversation.id}>
                  <SidebarMenuButton asChild isActive={activeId === conversation.id} className="pr-8">
                    <Link href={`/qa/${conversation.id}`} onClick={closeMobileSidebar}>
                      <MessagesSquare aria-hidden />
                      <span className="truncate">{conversation.title}</span>
                    </Link>
                  </SidebarMenuButton>

                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <SidebarMenuAction
                        showOnHover
                        aria-label={`Tùy chọn hội thoại ${conversation.title}`}
                        onClick={(event) => event.stopPropagation()}
                        onKeyDown={(event) => event.stopPropagation()}
                      >
                        <MoreHorizontal aria-hidden />
                      </SidebarMenuAction>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent
                      side={isMobile ? 'bottom' : 'right'}
                      align="start"
                      onClick={(event) => event.stopPropagation()}
                    >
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
                          setDeleteTarget(conversation);
                        }}
                      >
                        <Trash2 className="size-4" aria-hidden />
                        Xóa
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          )}
        </SidebarGroupContent>
      </SidebarGroup>

      <Dialog
        open={renameTarget !== null}
        onOpenChange={(open) => {
          if (!open) closeRename();
        }}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Đổi tên hội thoại</DialogTitle>
            <DialogDescription>Nhập tên mới cho hội thoại.</DialogDescription>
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

      <ConfirmDialog
        isOpen={deleteTarget !== null}
        title="Xóa hội thoại"
        description={`Bạn có chắc muốn xóa hội thoại "${deleteTarget?.title ?? ''}"? Hành động này không thể hoàn tác.`}
        onConfirm={() => void confirmDelete()}
        onCancel={() => setDeleteTarget(null)}
        confirmText="Xóa"
      />
    </>
  );
}
