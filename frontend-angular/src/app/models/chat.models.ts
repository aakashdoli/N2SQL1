export type RoutingMode = 'auto' | 'sql' | 'document' | 'hybrid';
export type ApiConnectionState = 'checking' | 'connected' | 'ai_offline' | 'dotnet_offline';
export type FeedbackRating = 'correct' | 'wrong';
export type FeedbackReason =
  | 'wrong_sql'
  | 'wrong_answer'
  | 'wrong_source'
  | 'incomplete'
  | 'other';

export interface FeedbackReasonOption {
  value: FeedbackReason;
  label: string;
}

export const FEEDBACK_REASON_OPTIONS: readonly FeedbackReasonOption[] = [
  { value: 'wrong_sql', label: 'Wrong SQL' },
  { value: 'wrong_answer', label: 'Wrong answer' },
  { value: 'wrong_source', label: 'Wrong source' },
  { value: 'incomplete', label: 'Incomplete' },
  { value: 'other', label: 'Other' },
] as const;

export function formatFeedbackReason(reason: string | null | undefined): string {
  if (!reason) return '';
  const match = FEEDBACK_REASON_OPTIONS.find((opt) => opt.value === reason);
  return match ? match.label : reason.replace(/_/g, ' ');
}

export interface Citation {
  source: string;
  page: number;
  score: number;
  text: string;
}

export interface ChatRequestPayload {
  question: string;
  mode: RoutingMode;
}

export interface ChatResponse {
  route: 'sql' | 'document' | 'hybrid';
  confidence: number;
  reason: string;
  answer: string;
  sql?: string | null;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  tables_used: string[];
  token_savings_pct?: number | null;
  citations: Citation[];
  historyId?: number | null;
}

export interface IndexedDocSummary {
  source: string;
  page_count: number;
  chunk_count: number;
}

export interface BackendStatus {
  status: string;
  database: string | null;
  tables: string[];
  documents: IndexedDocSummary[];
}

export interface FeedbackPayload {
  rating: FeedbackRating;
  reason?: FeedbackReason | null;
}

export interface HistoryItem {
  id: number;
  createdAtUtc: string;
  question: string;
  route: string;
  generatedSql: string | null;
  succeeded: boolean;
  responseTimeMs: number;
  feedback: FeedbackRating | null;
  feedbackReason: FeedbackReason | null;
  feedbackAtUtc: string | null;
}

export interface HistoryPageResponse {
  items: HistoryItem[];
  page: number;
  pageSize: number;
  totalCount: number;
  totalPages: number;
}

export interface HistorySummaryResponse {
  totalQuestions: number;
  successfulQuestions: number;
  failedQuestions: number;
  feedbackCount: number;
  percentCorrect: number | null;
  percentCorrectDisplay: string;
  medianResponseTimeMs: number | null;
}

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  text: string;
  route?: 'sql' | 'document' | 'hybrid';
  confidence?: number;
  sql?: string | null;
  columns?: string[];
  rows?: Record<string, unknown>[];
  rowCount?: number;
  tablesUsed?: string[];
  tokenSavingsPct?: number | null;
  citations?: Citation[];
  error?: string;
  historyId?: number | null;
  feedback?: FeedbackRating | null;
  feedbackReason?: FeedbackReason | null;
  feedbackSaving?: boolean;
  feedbackError?: string | null;
}
