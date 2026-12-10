import type { Metadata } from 'next';
import { QaClient } from './qa-client';

export const metadata: Metadata = {
  title: 'Hỏi đáp RAG | Legal AI',
  description: 'Hỏi đáp pháp luật với RAG streaming và trích dẫn điều luật.',
};

export default function QaPage() {
  return <QaClient />;
}
