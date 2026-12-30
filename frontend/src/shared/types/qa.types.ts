/**
 * Types frontend cho API Contract V2 (§3, §5) — external camelCase.
 * Chỉ khai báo field có trong contract; internal snake_case không xuất hiện ở đây.
 */

/** Chế độ hỏi đáp (`RagMode` trong contract). */
export type QaMode = 'content' | 'scenario';

/** Alias theo tên dùng trong contract cho `mode` của hội thoại/request. */
export type RagMode = QaMode;

/** Một trích dẫn pháp lý đã được làm sạch metadata retrieval (contract §3.4). */
export interface RagCitation {
  citationId: number;
  nodeId: string;
  documentId: string;
  documentName: string | null;
  parentId: string | null;
  title: string | null;
  citation: string;
  content: string;
}

/** Văn bản liên quan đi kèm câu trả lời (contract §3.5). */
export interface RelevantDocument {
  documentId: string;
  documentName: string | null;
  number: string | null;
  title: string | null;
  citation: string | null;
  effectiveFrom: string | null;
  status: string | null;
}

/** Hội thoại RAG (contract §3.6). */
export interface RagConversation {
  id: string;
  userId: string | null;
  title: string;
  mode: RagMode;
  createdAt: string;
  updatedAt: string;
}

/** Người gửi tin nhắn RAG (contract §3.7). */
export type RagMessageSender = 'user' | 'assistant';

/** Đánh giá của người dùng cho câu trả lời assistant. */
export type QaFeedbackRating = 'up' | 'down';

/** Lý do đánh giá tiêu cực. */
export type QaFeedbackReason =
  | 'sai_can_cu'
  | 'thieu_du_kien'
  | 'ket_luan_sai'
  | 'khong_lien_quan'
  | 'khac';

/** Feedback của user cho một tin nhắn assistant. */
export interface QaFeedback {
  id: string;
  messageId: string;
  conversationId: string;
  rating: QaFeedbackRating;
  reason: QaFeedbackReason | null;
  comment: string | null;
  createdAt: string;
  updatedAt: string;
}

/** Body tạo/cập nhật feedback. */
export interface QaFeedbackUpsertRequest {
  rating: QaFeedbackRating;
  reason?: QaFeedbackReason | null;
  comment?: string | null;
}

/** Tin nhắn RAG, `citations` đã denormalize trong DB (contract §3.7). */
export interface RagMessage {
  id: string;
  conversationId: string;
  sender: RagMessageSender;
  content: string;
  citations: RagCitation[] | null;
  metadata: Record<string, unknown> | null;
  feedback?: QaFeedback | null;
  createdAt: string;
}

/** Thông tin hiệu năng trả về cùng answer (contract §3.8). */
export interface RagUsage {
  latencyMs: number;
}

/** Request tạo hội thoại (contract §3.9, §5.3). */
export interface QaConversationCreateRequest {
  title?: string;
  mode?: RagMode;
}

/** Request đổi tên hội thoại (contract §3.10, §5.6). */
export interface QaConversationUpdateRequest {
  title: string;
}

/** Request sync (contract §5.2). */
export interface QaSyncRequest {
  input: string;
  mode?: QaMode;
  conversationId?: string | null;
}

/** Snapshot kết quả sync trả về sau khi pipeline hoàn tất (contract §5.2). */
export interface QaSyncResult {
  conversationId: string;
  userMessageId: string;
  assistantMessageId: string;
  runId: string;
  runCode: string;
  mode: QaMode;
  answer: string;
  relevantLaws: RagCitation[];
  citations: RagCitation[];
  relevantDocuments: RelevantDocument[];
  usage: RagUsage;
}

/** Tóm tắt một run RAG của hội thoại. */
export interface QaRunSummary {
  runCode: string;
  assistantMessageId: string | null;
  mode: QaMode;
  status: string;
  latencyMs: number | null;
  createdAt: string;
  completedAt: string | null;
}

/** Một bước trong run RAG. `outputData` là JSONB gốc từ backend (snake_case bên trong). */
export interface QaRunStep {
  stepOrder: number;
  stepName: string;
  status: string;
  latencyMs: number | null;
  outputData: Record<string, unknown> | null;
  stats: Record<string, unknown> | null;
  errorMessage: string | null;
}

/** Chi tiết một run RAG kèm steps. */
export interface QaRunDetail {
  runCode: string;
  conversationId: string | null;
  assistantMessageId: string | null;
  mode: QaMode;
  status: string;
  input: string;
  answer: string | null;
  latencyMs: number | null;
  errorMessage: string | null;
  createdAt: string;
  completedAt: string | null;
  steps: QaRunStep[];
}

/** Một run trong bảng quản trị admin. */
export interface QaAdminRunSummary {
  runCode: string;
  conversationId: string | null;
  userId: string | null;
  userEmail: string | null;
  userUsername: string | null;
  userFullName: string | null;
  assistantMessageId: string | null;
  mode: QaMode;
  status: string;
  latencyMs: number | null;
  inputPreview: string;
  errorMessage: string | null;
  createdAt: string;
  completedAt: string | null;
}

/** Số lượng run QA theo ngày cho biểu đồ xu hướng. */
export interface QaDailyRunCount {
  date: string;
  total: number;
  success: number;
  failed: number;
}

/** Số lượng feedback theo ngày cho biểu đồ xu hướng. */
export interface QaDailyFeedbackCount {
  date: string;
  up: number;
  down: number;
}

/** Thống kê run và feedback QA cho dashboard admin. */
export interface QaAdminStats {
  totalRuns: number;
  successRuns: number;
  failedRuns: number;
  runningRuns: number;
  contentRuns: number;
  scenarioRuns: number;
  avgLatencyMs: number | null;
  runsWithVerification: number;
  runsWithMissingFacts: number;
  feedbackTotal: number;
  feedbackUp: number;
  feedbackDown: number;
  feedbackByReason: Record<string, number>;
  dailyRuns: QaDailyRunCount[];
  dailyFeedback: QaDailyFeedbackCount[];
  trendDays: number;
}

/** Cấu hình runtime dạng JSON thô từ FastAPI `/config`. */
export type QaRuntimeConfig = Record<string, unknown>;

/** Dữ liệu health từ FastAPI `/health`, gồm trạng thái dịch vụ và tài nguyên. */
export interface QaHealthStatus {
  status: string;
  appName: string;
  appVersion: string;
  servicesReady: boolean;
  neo4jConnected: boolean;
  cpuPercent?: number | null;
  ramUsedMb?: number | null;
  ramTotalMb?: number | null;
  ramPercent?: number | null;
  uptimeSeconds?: number | null;
}

/** Request stream debug/test — không auth, không ghi DB (contract §5.1). */
export interface QaStreamRequest {
  input: string;
  mode?: QaMode;
}

/** Tên bước pipeline — giá trị snake_case theo contract §5.1. */
export type StepName =
  | 'retrieval'
  | 'rule_retrieval'
  | 'fact_extraction'
  | 'verification'
  | 'generation';

/** Trạng thái bước pipeline (contract §5.1). */
export type StepStatus = 'started' | 'running' | 'completed' | 'failed' | 'skipped';

/** Payload event `meta`. */
export interface QaStreamMetaPayload {
  mode: QaMode;
}

/** Payload event `step` — `data` do từng bước quy định, đọc an toàn ở UI. */
export interface QaStreamStepPayload {
  step: StepName;
  status: StepStatus;
  data: Record<string, unknown>;
}

/** Payload event `delta`. */
export interface QaStreamDeltaPayload {
  text: string;
}

/** Payload event `done`. */
export interface QaStreamDonePayload {
  answer: string;
  citations: RagCitation[];
  relevantLaws: RagCitation[];
  relevantDocuments: RelevantDocument[];
  usage: RagUsage;
}

/** Payload event `error`. */
export interface QaStreamErrorPayload {
  errorCode: string;
  message: string;
  runId: string | null;
}

/** SSE event — tên event lower-case, key data camelCase (contract §5.1). */
export type QaStreamEvent =
  | { event: 'meta'; data: QaStreamMetaPayload }
  | { event: 'step'; data: QaStreamStepPayload }
  | { event: 'delta'; data: QaStreamDeltaPayload }
  | { event: 'done'; data: QaStreamDonePayload }
  | { event: 'error'; data: QaStreamErrorPayload };

/** Callback nhận event SSE đã parse thành type. */
export type QaStreamEventHandler = (event: QaStreamEvent) => void;
