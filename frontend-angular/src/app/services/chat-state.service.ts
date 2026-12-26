import { Injectable, inject, signal } from '@angular/core';

import {
  ApiConnectionState,
  BackendStatus,
  ChatMessage,
  FeedbackRating,
  FeedbackReason,
  RoutingMode,
} from '../models/chat.models';
import { N2sqlService, formatApiError } from './n2sql.service';

@Injectable({ providedIn: 'root' })
export class ChatStateService {
  private readonly api = inject(N2sqlService);
  private nextId = 1;

  readonly messages = signal<ChatMessage[]>([]);
  readonly mode = signal<RoutingMode>('auto');
  readonly draftQuestion = signal('');
  readonly loading = signal(false);

  readonly connectionState = signal<ApiConnectionState>('checking');
  readonly status = signal<BackendStatus | null>(null);
  readonly statusLoading = signal(false);
  readonly statusError = signal<string | null>(null);

  refreshStatus(): void {
    this.statusLoading.set(true);
    this.statusError.set(null);
    this.connectionState.set('checking');

    // Check .NET API first via /healthz, then check the Python AI service via /api/status
    this.api.getHealthz().subscribe({
      next: () => {
        this.api.getStatus().subscribe({
          next: (data) => {
            this.status.set(data);
            this.connectionState.set('connected');
            this.statusLoading.set(false);
          },
          error: (err) => {
            this.status.set(null);
            this.connectionState.set('ai_offline');
            this.statusError.set(
              formatApiError(err, 'The AI service is offline. Make sure the Python API is running.'),
            );
            this.statusLoading.set(false);
          },
        });
      },
      error: (err) => {
        this.status.set(null);
        this.connectionState.set('dotnet_offline');
        this.statusError.set(
          formatApiError(err, 'Cannot reach the .NET API. Make sure the .NET backend is running.'),
        );
        this.statusLoading.set(false);
      },
    });
  }

  addMessage(msg: Omit<ChatMessage, 'id'>): number {
    const id = this.nextId++;
    this.messages.update((list) => [...list, { ...msg, id }]);
    return id;
  }

  updateMessage(id: number, patch: Partial<ChatMessage>): void {
    this.messages.update((list) =>
      list.map((m) => (m.id === id ? { ...m, ...patch } : m)),
    );
  }

  setMessageFeedback(
    id: number,
    feedback: FeedbackRating | null,
    feedbackReason: FeedbackReason | null,
  ): void {
    this.updateMessage(id, {
      feedback,
      feedbackReason,
      feedbackSaving: false,
      feedbackError: null,
    });
  }

  clearMessages(): void {
    this.messages.set([]);
  }
}
