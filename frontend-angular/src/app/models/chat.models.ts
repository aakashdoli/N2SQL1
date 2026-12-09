export type RoutingMode = 'auto' | 'sql' | 'document' | 'hybrid';
export type ProviderType = 'gemini' | 'bedrock';

export interface Citation {
  source: string;
  page: number;
  score: number;
  text: string;
}

export interface QueryRequestPayload {
  question: string;
  mode: RoutingMode;
  provider: ProviderType;
  api_key?: string;
}

export interface QueryResponse {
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
}
