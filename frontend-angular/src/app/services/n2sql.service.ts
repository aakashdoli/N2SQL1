import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { API_CONFIG } from '../config/api.config';
import {
  BackendStatus,
  ChatRequestPayload,
  ChatResponse,
  FeedbackPayload,
  HistoryItem,
  HistoryPageResponse,
  HistorySummaryResponse,
} from '../models/chat.models';

export function cleanAnswerText(text: string | null | undefined): string {
  if (!text) return '';
  return text.replace(/\\\$/g, '$');
}

export function formatApiError(err: unknown, fallback = 'Something went wrong. Please try again.'): string {
  if (err instanceof HttpErrorResponse) {
    if (err.status === 0) {
      return 'Cannot reach the .NET API. Make sure the .NET backend is running and try again.';
    }
    const body = err.error;
    if (body && typeof body === 'object') {
      const msg = (body as { error?: unknown; detail?: unknown }).error ??
        (body as { error?: unknown; detail?: unknown }).detail;
      if (typeof msg === 'string' && msg.trim().length > 0) {
        return msg.trim();
      }
    }
    if (typeof body === 'string' && body.trim().length > 0) {
      return body.trim();
    }
  }
  return fallback;
}

@Injectable({ providedIn: 'root' })
export class N2sqlService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = API_CONFIG.baseUrl.replace(/\/+$/, '');

  getHealthz(): Observable<{ status: string }> {
    return this.http.get<{ status: string }>(`${this.baseUrl}/healthz`);
  }

  getStatus(): Observable<BackendStatus> {
    return this.http.get<BackendStatus>(`${this.baseUrl}/api/status`);
  }

  sendChat(payload: ChatRequestPayload): Observable<ChatResponse> {
    return this.http.post<ChatResponse>(`${this.baseUrl}/api/chat`, payload);
  }

  uploadPdf(
    file: File,
    replace = true,
  ): Observable<{ source: string; chunks_indexed: number }> {
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('replace', String(replace));
    return this.http.post<{ source: string; chunks_indexed: number }>(
      `${this.baseUrl}/api/documents/upload`,
      form,
    );
  }

  deletePdf(sourceName: string): Observable<{ source: string; chunks_removed: number }> {
    return this.http.delete<{ source: string; chunks_removed: number }>(
      `${this.baseUrl}/api/documents/${encodeURIComponent(sourceName)}`,
    );
  }

  uploadDatabase(
    file: File,
    tableName?: string,
  ): Observable<{ database: string; tables: string[]; rows_loaded?: number }> {
    const form = new FormData();
    form.append('file', file, file.name);
    if (tableName) {
      form.append('table_name', tableName);
    }
    return this.http.post<{ database: string; tables: string[]; rows_loaded?: number }>(
      `${this.baseUrl}/api/database/upload`,
      form,
    );
  }

  deleteDatabase(): Observable<{ database: null; tables: string[] }> {
    return this.http.delete<{ database: null; tables: string[] }>(
      `${this.baseUrl}/api/database`,
    );
  }

  getHistory(page = 1, pageSize = 20): Observable<HistoryPageResponse> {
    const params = new HttpParams()
      .set('page', String(page))
      .set('pageSize', String(pageSize));
    return this.http.get<HistoryPageResponse>(`${this.baseUrl}/api/history`, { params });
  }

  submitFeedback(historyId: number, payload: FeedbackPayload): Observable<HistoryItem> {
    return this.http.post<HistoryItem>(
      `${this.baseUrl}/api/history/${historyId}/feedback`,
      payload,
    );
  }

  getSummary(): Observable<HistorySummaryResponse> {
    return this.http.get<HistorySummaryResponse>(`${this.baseUrl}/api/history/summary`);
  }
}
