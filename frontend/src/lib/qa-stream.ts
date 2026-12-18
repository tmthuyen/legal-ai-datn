import type {
  QaStreamDonePayload,
  QaStreamErrorPayload,
  QaStreamEvent,
  QaStreamEventHandler,
  QaStreamMetaPayload,
  QaStreamRequest,
  QaStreamStepPayload,
  QaStreamDeltaPayload,
} from '@/shared/types/qa.types';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? '';

const STREAM_EVENT_NAMES = ['meta', 'step', 'delta', 'done', 'error'] as const;

type StreamEventName = (typeof STREAM_EVENT_NAMES)[number];

/** Options của client SSE — stream debug không cần auth. */
export interface StreamQaOptions extends QaStreamRequest {
  signal?: AbortSignal;
  onEvent: QaStreamEventHandler;
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const isStreamEventName = (value: string): value is StreamEventName =>
  STREAM_EVENT_NAMES.some((name) => name === value);

/** Chuyển JSON data của một block SSE thành payload có type theo contract. */
function toStreamEvent(eventName: StreamEventName, data: Record<string, unknown>): QaStreamEvent {
  switch (eventName) {
    case 'meta':
      return { event: 'meta', data: data as unknown as QaStreamMetaPayload };
    case 'step':
      return { event: 'step', data: data as unknown as QaStreamStepPayload };
    case 'delta':
      return { event: 'delta', data: data as unknown as QaStreamDeltaPayload };
    case 'done':
      return { event: 'done', data: data as unknown as QaStreamDonePayload };
    case 'error':
      return { event: 'error', data: data as unknown as QaStreamErrorPayload };
  }
}

/** Parse một block `event:`/`data:` (có thể nhiều dòng data) — bỏ block không hợp lệ. */
function parseSseBlock(block: string): QaStreamEvent | null {
  const lines = block.split('\n');
  let rawEvent = 'message';
  const dataLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith('event:')) {
      rawEvent = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim());
    }
  }

  if (dataLines.length === 0 || !isStreamEventName(rawEvent)) return null;

  try {
    const parsed: unknown = JSON.parse(dataLines.join('\n'));
    if (!isRecord(parsed)) return null;
    return toStreamEvent(rawEvent, parsed);
  } catch {
    return null;
  }
}

/**
 * Gọi `POST /ai/qa/stream` và parse SSE theo từng block `\n\n`.
 * Hỗ trợ multi-line `data`, abort qua `signal`, bỏ event không đúng contract.
 */
export async function streamQa({ input, mode, signal, onEvent }: StreamQaOptions): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/ai/qa/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify({ input, mode }),
    signal,
  });

  if (!response.ok) {
    let message = `QA stream failed: ${response.status}`;
    try {
      const body: unknown = await response.json();
      if (isRecord(body) && typeof body.message === 'string' && body.message) {
        message = body.message;
      }
    } catch {
      message = `QA stream failed: ${response.status}`;
    }
    throw new Error(message);
  }

  if (!response.body) {
    throw new Error('QA stream không có body.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const flush = (block: string) => {
    const event = parseSseBlock(block.trim());
    if (event) onEvent(event);
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() ?? '';

      for (const block of blocks) {
        flush(block);
      }
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      flush(buffer);
    }
  } finally {
    reader.releaseLock();
  }
}
