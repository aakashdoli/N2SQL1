import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import {
  BackendStatus,
  QueryRequestPayload,
  QueryResponse,
} from '../models/chat.models';

@Injectable({ providedIn: 'root' })
export class N2sqlService {
  private readonly http = inject(HttpClient);

  getStatus(webhookBaseUrl: string): Observable<BackendStatus> {
    const base = webhookBaseUrl.replace(/\/+$/, '');
    return this.http.get<BackendStatus>(`${base}/api/status`);
  }

  sendChat(
    webhookBaseUrl: string,
    payload: QueryRequestPayload,
  ): Observable<QueryResponse> {
    const base = webhookBaseUrl.replace(/\/+$/, '');
    return this.http.post<QueryResponse>(`${base}/api/chat`, payload);
  }

  uploadPdf(
    apiBaseUrl: string,
    file: File,
    replace = true,
  ): Observable<{ source: string; chunks_indexed: number }> {
    const base = apiBaseUrl.replace(/\/+$/, '');
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('replace', String(replace));
    return this.http.post<{ source: string; chunks_indexed: number }>(
      `${base}/api/documents/upload`,
      form,
    );
  }

  deletePdf(apiBaseUrl: string, sourceName: string): Observable<{ source: string; chunks_removed: number }> {
    const base = apiBaseUrl.replace(/\/+$/, '');
    return this.http.delete<{ source: string; chunks_removed: number }>(
      `${base}/api/documents/${encodeURIComponent(sourceName)}`,
    );
  }

  uploadDatabase(
    apiBaseUrl: string,
    file: File,
    tableName?: string,
  ): Observable<{ database: string; tables: string[]; rows_loaded?: number }> {
    const base = apiBaseUrl.replace(/\/+$/, '');
    const form = new FormData();
    form.append('file', file, file.name);
    if (tableName) {
      form.append('table_name', tableName);
    }
    return this.http.post<{ database: string; tables: string[]; rows_loaded?: number }>(
      `${base}/api/database/upload`,
      form,
    );
  }

  deleteDatabase(apiBaseUrl: string): Observable<{ database: null; tables: string[] }> {
    const base = apiBaseUrl.replace(/\/+$/, '');
    return this.http.delete<{ database: null; tables: string[] }>(`${base}/api/database`);
  }
}
