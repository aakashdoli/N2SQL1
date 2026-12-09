import { CommonModule } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import {
  BackendStatus,
  ChatMessage,
  ProviderType,
  RoutingMode,
} from './models/chat.models';
import { N2sqlService } from './services/n2sql.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  private readonly api = inject(N2sqlService);

  // Connection settings
  webhookUrl = 'http://127.0.0.1:8080';
  pythonApiUrl = 'http://127.0.0.1:8001';
  provider: ProviderType = 'gemini';
  apiKey = '';
  mode: RoutingMode = 'auto';

  // Dialogflow CX Messenger embed settings (optional)
  dfProjectId = '';
  dfAgentId = '';
  dfLocation = 'global';
  dfWidgetMounted = signal(false);

  // Reactive UI state using Angular Signals
  question = '';
  loading = signal(false);
  uploading = signal(false);
  uploadingDb = signal(false);
  uploadNotice = signal<string | null>(null);
  dbUploadNotice = signal<string | null>(null);
  status = signal<BackendStatus | null>(null);
  statusError = signal<string | null>(null);
  messages = signal<ChatMessage[]>([]);

  private nextId = 1;

  ngOnInit(): void {
    this.apiKey = sessionStorage.getItem('n2sql_gemini_key') || '';
    this.refreshStatus();
  }

  onApiKeyChange(value: string): void {
    this.apiKey = value;
    sessionStorage.setItem('n2sql_gemini_key', value);
  }

  refreshStatus(): void {
    this.statusError.set(null);
    this.api.getStatus(this.webhookUrl).subscribe({
      next: (data) => this.status.set(data),
      error: () =>
        this.statusError.set(
          'Backend offline. Start the Python API (:8001) and Node.js webhook (:8080).',
        ),
    });
  }

  onPdfSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;

    this.uploading.set(true);
    this.uploadNotice.set(null);
    this.api.uploadPdf(this.pythonApiUrl, file, true).subscribe({
      next: (res) => {
        this.uploadNotice.set(
          `Loaded ${res.source} (${res.chunks_indexed} chunk${res.chunks_indexed === 1 ? '' : 's'}) — old document cache cleared`,
        );
        this.messages.set([]);
        this.uploading.set(false);
        this.refreshStatus();
        input.value = '';
      },
      error: (err) => {
        this.uploadNotice.set(
          `Upload failed: ${err?.error?.detail || err?.message || 'Unknown error'}`,
        );
        this.uploading.set(false);
      },
    });
  }

  removePdf(sourceName: string): void {
    this.api.deletePdf(this.pythonApiUrl, sourceName).subscribe({
      next: () => {
        this.uploadNotice.set(`Removed ${sourceName}`);
        this.messages.set([]);
        this.refreshStatus();
      },
    });
  }

  onDatabaseSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;

    const stem = file.name.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_]/g, '_');
    const safeTable = /^[A-Za-z_]/.test(stem) ? stem.slice(0, 64) : `data_${stem.slice(0, 58)}`;

    this.uploadingDb.set(true);
    this.dbUploadNotice.set(null);
    this.api.uploadDatabase(this.pythonApiUrl, file, safeTable).subscribe({
      next: (res) => {
        const rowsInfo =
          typeof res.rows_loaded === 'number' ? ` (${res.rows_loaded.toLocaleString()} rows)` : '';
        this.dbUploadNotice.set(
          `Loaded ${res.database} — ${res.tables.length} table${res.tables.length === 1 ? '' : 's'}${rowsInfo}`,
        );
        this.messages.set([]);
        this.uploadingDb.set(false);
        this.refreshStatus();
        input.value = '';
      },
      error: (err) => {
        this.dbUploadNotice.set(
          `DB upload failed: ${err?.error?.detail || err?.message || 'Unknown error'}`,
        );
        this.uploadingDb.set(false);
      },
    });
  }

  removeDatabase(): void {
    this.api.deleteDatabase(this.pythonApiUrl).subscribe({
      next: () => {
        this.dbUploadNotice.set('Database unloaded');
        this.messages.set([]);
        this.refreshStatus();
      },
    });
  }

  sendMessage(): void {
    const q = this.question.trim();
    if (!q || this.loading()) return;

    this.messages.update((list) => [
      ...list,
      { id: this.nextId++, role: 'user', text: q },
    ]);
    this.question = '';
    this.loading.set(true);

    this.api
      .sendChat(this.webhookUrl, {
        question: q,
        mode: this.mode,
        provider: this.provider,
        ...(this.apiKey.trim() ? { api_key: this.apiKey.trim() } : {}),
      })
      .subscribe({
        next: (res) => {
          this.messages.update((list) => [
            ...list,
            {
              id: this.nextId++,
              role: 'assistant',
              text: res.answer,
              route: res.route,
              confidence: res.confidence,
              sql: res.sql,
              columns: res.columns,
              rows: res.rows,
              rowCount: res.row_count,
              tablesUsed: res.tables_used,
              tokenSavingsPct: res.token_savings_pct,
              citations: res.citations,
            },
          ]);
          this.loading.set(false);
        },
        error: (err) => {
          const detail =
            err?.error?.detail ||
            err?.error?.error ||
            err?.message ||
            'Failed to reach Node.js webhook.';
          this.messages.update((list) => [
            ...list,
            {
              id: this.nextId++,
              role: 'assistant',
              text: '',
              error: detail,
            },
          ]);
          this.loading.set(false);
        },
      });
  }

  clearChat(): void {
    this.messages.set([]);
  }

  mountDialogflowMessenger(): void {
    const projectId = this.dfProjectId.trim();
    const agentId = this.dfAgentId.trim();
    if (!projectId || !agentId || this.dfWidgetMounted()) return;

    // Load official Google Cloud Dialogflow CX Messenger bundle dynamically
    if (!document.getElementById('df-messenger-script')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href =
        'https://www.gstatic.com/dialogflow-console/fast/df-messenger/prod/v1/themes/df-messenger-default.css';
      document.head.appendChild(link);

      const script = document.createElement('script');
      script.id = 'df-messenger-script';
      script.src =
        'https://www.gstatic.com/dialogflow-console/fast/df-messenger/prod/v1/df-messenger.js';
      document.body.appendChild(script);
    }

    const existing = document.querySelector('df-messenger');
    if (existing) existing.remove();

    const messenger = document.createElement('df-messenger');
    messenger.setAttribute('location', this.dfLocation.trim() || 'global');
    messenger.setAttribute('project-id', projectId);
    messenger.setAttribute('agent-id', agentId);
    messenger.setAttribute('language-code', 'en');

    const bubble = document.createElement('df-messenger-chat-bubble');
    bubble.setAttribute('chat-title', 'N2SQL Virtual Assistant');
    messenger.appendChild(bubble);

    document.body.appendChild(messenger);
    this.dfWidgetMounted.set(true);
  }

  formatPercent(score: number): number {
    return Math.round(score * 100);
  }
}
