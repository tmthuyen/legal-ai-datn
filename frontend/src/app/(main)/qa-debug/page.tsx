import type { Metadata } from 'next';
import { QaDebugClient } from './qa-debug-client';

export const metadata: Metadata = {
  title: 'Stream QA (Debug) | Legal AI',
  description: 'Trang debug luồng QA stream SSE — không lưu database.',
};

export default function QaDebugPage() {
  return <QaDebugClient />;
}
