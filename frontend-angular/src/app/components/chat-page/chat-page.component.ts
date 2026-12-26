import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import {
  ChatMessage,
  FEEDBACK_REASON_OPTIONS,
  FeedbackReason,
  RoutingMode,
  formatFeedbackReason,
} from '../../models/chat.models';
import { ChatStateService } from '../../services/chat-state.service';
import {
  N2sqlService,
  cleanAnswerText,
  formatApiError,
} from '../../services/n2sql.service';
import { UploadPanelComponent } from '../upload-panel/upload-panel.component';

@Component({
  selector: 'app-chat-page',
  standalone: true,
  imports: [CommonModule, FormsModule, UploadPanelComponent],
  templateUrl: './chat-page.component.html',
  styleUrl: './chat-page.component.css',
})
export class ChatPageComponent implements OnInit {
  private readonly api = inject(N2sqlService);
  readonly state = inject(ChatStateService);

  readonly reasonOptions = FEEDBACK_REASON_OPTIONS;
  readonly wrongPickerMessageId = signal<number | null>(null);
  readonly selectedReason = signal<FeedbackReason | null>(null);

  private readonly pensionSampleQuestions = [
    'How many customers are in each pension plan type?',
    'What is the total contribution amount in SEK for each year?',
    'Which 5 customers have the highest total approved claim payouts in SEK?',
  ];

  private readonly restaurantSampleQuestions = [
    'How many stores are there?',
    'How many customers are in each loyalty tier?',
    'What are the top 3 menu items by price?',
  ];

  readonly sampleQuestions = computed<string[]>(() => {
    const db = this.state.status()?.database?.toLowerCase() ?? '';
    if (db === 'pension.db') {
      return this.pensionSampleQuestions;
    }
    if (db === 'enterprise.db') {
      return this.restaurantSampleQuestions;
    }
    return [];
  });

  ngOnInit(): void {
    if (!this.state.status() && !this.state.statusLoading()) {
      this.state.refreshStatus();
    }
  }

  onModeChange(mode: RoutingMode): void {
    this.state.mode.set(mode);
  }

  onQuestionChange(value: string): void {
    this.state.draftQuestion.set(value);
  }

  useSampleQuestion(sample: string): void {
    this.state.draftQuestion.set(sample);
    this.sendMessage();
  }

  sendMessage(): void {
    const q = this.state.draftQuestion().trim();
    if (!q || this.state.loading()) return;

    this.state.addMessage({ role: 'user', text: q });
    this.state.draftQuestion.set('');
    this.state.loading.set(true);

    this.api
      .sendChat({
        question: q,
        mode: this.state.mode(),
      })
      .subscribe({
        next: (res) => {
          this.state.addMessage({
            role: 'assistant',
            text: cleanAnswerText(res.answer),
            route: res.route,
            confidence: res.confidence,
            sql: res.sql,
            columns: res.columns ?? [],
            rows: res.rows ?? [],
            rowCount: res.row_count,
            tablesUsed: res.tables_used ?? [],
            tokenSavingsPct: res.token_savings_pct,
            citations: res.citations ?? [],
            historyId: typeof res.historyId === 'number' ? res.historyId : null,
            feedback: null,
            feedbackReason: null,
          });
          this.state.loading.set(false);
        },
        error: (err) => {
          this.state.addMessage({
            role: 'assistant',
            text: '',
            error: formatApiError(err, 'Could not get an answer. Please try again.'),
            historyId: null,
          });
          this.state.loading.set(false);
        },
      });
  }

  canRate(msg: ChatMessage): boolean {
    return msg.role === 'assistant' && !msg.error && typeof msg.historyId === 'number';
  }

  markCorrect(msg: ChatMessage): void {
    if (!this.canRate(msg) || msg.feedbackSaving) return;
    if (this.wrongPickerMessageId() === msg.id) {
      this.closeWrongPicker();
    }

    this.state.updateMessage(msg.id, { feedbackSaving: true, feedbackError: null });
    this.api.submitFeedback(msg.historyId!, { rating: 'correct' }).subscribe({
      next: (saved) => {
        this.state.setMessageFeedback(msg.id, saved.feedback, saved.feedbackReason);
      },
      error: (err) => {
        this.state.updateMessage(msg.id, {
          feedbackSaving: false,
          feedbackError: formatApiError(err, 'Could not save feedback.'),
        });
      },
    });
  }

  openWrongPicker(msg: ChatMessage): void {
    if (!this.canRate(msg) || msg.feedbackSaving) return;
    if (this.wrongPickerMessageId() === msg.id) {
      this.closeWrongPicker();
      return;
    }
    this.wrongPickerMessageId.set(msg.id);
    this.selectedReason.set(msg.feedback === 'wrong' ? (msg.feedbackReason ?? null) : null);
  }

  closeWrongPicker(): void {
    this.wrongPickerMessageId.set(null);
    this.selectedReason.set(null);
  }

  selectReason(reason: FeedbackReason): void {
    this.selectedReason.set(this.selectedReason() === reason ? null : reason);
  }

  submitWrongFeedback(msg: ChatMessage): void {
    if (!this.canRate(msg) || msg.feedbackSaving) return;
    const reason = this.selectedReason();

    this.state.updateMessage(msg.id, { feedbackSaving: true, feedbackError: null });
    this.api
      .submitFeedback(msg.historyId!, {
        rating: 'wrong',
        ...(reason ? { reason } : {}),
      })
      .subscribe({
        next: (saved) => {
          this.state.setMessageFeedback(msg.id, saved.feedback, saved.feedbackReason);
          this.closeWrongPicker();
        },
        error: (err) => {
          this.state.updateMessage(msg.id, {
            feedbackSaving: false,
            feedbackError: formatApiError(err, 'Could not save feedback.'),
          });
        },
      });
  }

  clearChat(): void {
    this.closeWrongPicker();
    this.state.clearMessages();
  }

  formatPercent(score: number): number {
    return Math.round(score * 100);
  }

  reasonLabel(reason: FeedbackReason | null | undefined): string {
    return formatFeedbackReason(reason);
  }

  formatCell(value: unknown): string {
    if (value === null || value === undefined) return '—';
    return cleanAnswerText(String(value));
  }
}
