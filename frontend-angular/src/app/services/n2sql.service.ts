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

  uploadPdf(apiBaseUrl: string, file: File): Observable<{ source: string; chunks_indexed: number }> {
    const base = apiBaseUrl.replace(/\/+$/, '');
    const form = new FormData();
    form.append('file', file, file.name);
    return this.http.post<{ source: string; chunks_indexed: number }>(
      `${base}/api/documents/upload`,
      form,
    );
  }
}
