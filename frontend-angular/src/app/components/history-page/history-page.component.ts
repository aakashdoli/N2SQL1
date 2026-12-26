import { CommonModule } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';

import {
  FeedbackReason,
  HistoryItem,
  HistorySummaryResponse,
  formatFeedbackReason,
} from '../../models/chat.models';
import { N2sqlService, formatApiError } from '../../services/n2sql.service';

@Component({
  selector: 'app-history-page',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './history-page.component.html',
  styleUrl: './history-page.component.css',
})
export class HistoryPageComponent implements OnInit {
  private readonly api = inject(N2sqlService);

  readonly pageSize = 10;
  readonly page = signal(1);
  readonly totalPages = signal(0);
  readonly totalCount = signal(0);
  readonly items = signal<HistoryItem[]>([]);
  readonly summary = signal<HistorySummaryResponse | null>(null);
  readonly loading = signal(false);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    this.load(1);
  }

  load(targetPage: number): void {
    this.loading.set(true);
    this.error.set(null);

    forkJoin({
      summary: this.api.getSummary(),
      history: this.api.getHistory(targetPage, this.pageSize),
    }).subscribe({
      next: ({ summary, history }) => {
        this.summary.set(summary);
        this.items.set(history.items);
        this.page.set(history.page);
        this.totalPages.set(history.totalPages);
        this.totalCount.set(history.totalCount);
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(formatApiError(err, 'Could not load history.'));
        this.loading.set(false);
      },
    });
  }

  previousPage(): void {
    if (this.page() > 1 && !this.loading()) {
      this.load(this.page() - 1);
    }
  }

  nextPage(): void {
    if (this.page() < this.totalPages() && !this.loading()) {
      this.load(this.page() + 1);
    }
  }

  refresh(): void {
    this.load(this.page());
  }

  formatLocalTime(isoUtc: string): string {
    const date = new Date(isoUtc);
    if (Number.isNaN(date.getTime())) {
      return isoUtc;
    }
    return new Intl.DateTimeFormat(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  }

  formatMedianMs(ms: number | null): string {
    if (ms === null || ms === undefined) return '—';
    return `${Math.round(ms).toLocaleString()} ms`;
  }

  formatRatingCount(count: number): string {
    return `${count} ${count === 1 ? 'rating' : 'ratings'}`;
  }

  reasonLabel(reason: FeedbackReason | null | undefined): string {
    return formatFeedbackReason(reason);
  }
}
