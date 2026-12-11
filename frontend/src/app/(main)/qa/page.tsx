import type { Metadata } from 'next';
import { QaClient } from './qa-client';

export const metadata: Metadata = {
  title: 'Hỏi đáp pháp lý | Legal AI',
  description: 'Hỏi đáp pháp lý dựa trên nội dung/tình huống',
};

export default function QaPage() {
  return <QaClient />;
}
