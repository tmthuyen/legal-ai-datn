import { R } from 'vitest/dist/chunks/environment.LoooBwUu.js';

export type QaMode = 'content' | 'scenario';

export type QaEventData = Record<string, unknown>;

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export interface StreamQaOptions {
  input: string;
  mode: QaMode;
  accessToken: string | null;
  signal?: AbortSignal;
  onEvent: (event: string, data: QaEventData) => void;
}

export type BaseStepData<TStep extends string, TData> = {
  step: TStep;
  status: 'started' | 'running' | 'completed' | 'failed';
  data: TData;
};

/** Retrieval step data */
export type RetrievalStepData = BaseStepData<
  'retrieval',
  {
    relevant_laws: Array<Record<string, unknown>>;
    relevant_documents: Array<{
      document_id: string;
      document_name: string;
      citation: string;
    }>;
  }
>;

/** Fact extraction step data */
export type FactExtractionStepData = BaseStepData<
  'fact_extraction',
  {
    extracted_facts: Array<Record<string, unknown>>;
  }
>;

/** Step event data */
export type StepEventData = RetrievalStepData | FactExtractionStepData;

/**
 * Gọi API RAG streaming `/qa/test` và parse SSE.
 *
 * Không hardcode URL/token trong component; component truyền token từ auth store.
 */
export async function streamQaTest({
  input,
  mode,
  accessToken,
  signal,
  onEvent,
}: StreamQaOptions): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/ai/qa/test`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    body: JSON.stringify({ input, mode }),
    signal,
  });

  if (!response.ok) {
    const message = await response.text();
    throw new Error(message || `QA stream failed: ${response.status}`);
  }

  if (!response.body) {
    throw new Error('QA stream không có body.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    buffer = buffer.replace(/\r\n/g, '\n');

    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() ?? '';

    for (const block of blocks) {
      const lines = block.split('\n');
      let event = 'message';
      const dataLines: string[] = [];

      for (const line of lines) {
        if (line.startsWith('event:')) {
          event = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length === 0) continue;

      const parsed = JSON.parse(dataLines.join('\n')) as QaEventData;
      onEvent(event, parsed);
    }
  }
}
