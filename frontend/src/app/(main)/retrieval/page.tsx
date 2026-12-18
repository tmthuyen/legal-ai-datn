import type { Metadata } from 'next';
import { Suspense } from 'react';
import Spining from '@/components/loading/spining';
import { ChatWorkbench } from './chat-workbench';

export const metadata: Metadata = {
  title: 'Truy vấn pháp luật',
  description: 'Truy vấn thông tin luật dựa trên câu hỏi hoặc tình huống pháp lý',
};

/**
 * Trang hỏi đáp pháp luật.
 *
 * `ChatWorkbench` đọc `?q=` từ URL nên phải bọc trong `Suspense` (quy ước Next 15+
 * với `useSearchParams`).
 */
export default function ChatPage() {
  return (
    <Suspense fallback={<Spining />}>
      <ChatWorkbench />
    </Suspense>
  );
}
