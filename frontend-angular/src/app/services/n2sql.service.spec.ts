import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { API_CONFIG } from '../config/api.config';
import {
  N2sqlService,
  cleanAnswerText,
  formatApiError,
} from './n2sql.service';

describe('N2sqlService', () => {
  let service: N2sqlService;
  let httpMock: HttpTestingController;
  const baseUrl = API_CONFIG.baseUrl.replace(/\/+$/, '');

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(N2sqlService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('calls only the configured .NET API for healthz and status', () => {
    service.getHealthz().subscribe((res) => {
      expect(res.status).toBe('ok');
    });

    const healthReq = httpMock.expectOne(`${baseUrl}/healthz`);
    expect(healthReq.request.method).toBe('GET');
    healthReq.flush({ status: 'ok' });

    service.getStatus().subscribe((res) => {
      expect(res.database).toBe('enterprise.db');
      expect(res.tables).toEqual(['stores']);
    });

    const req = httpMock.expectOne(`${baseUrl}/api/status`);
    expect(req.request.method).toBe('GET');
    req.flush({ status: 'ok', database: 'enterprise.db', tables: ['stores'], documents: [] });
  });

  it('posts chat questions to .NET /api/chat without any API key', () => {
    service.sendChat({ question: 'How many stores?', mode: 'auto' }).subscribe((res) => {
      expect(res.historyId).toBe(7);
      expect(res.answer).toContain('12');
    });

    const req = httpMock.expectOne(`${baseUrl}/api/chat`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ question: 'How many stores?', mode: 'auto' });
    expect('api_key' in req.request.body).toBeFalse();
    req.flush({
      route: 'sql',
      confidence: 1,
      reason: 'SQL',
      answer: 'There are 12 stores.',
      sql: 'SELECT COUNT(*) FROM stores;',
      columns: ['count'],
      rows: [{ count: 12 }],
      row_count: 1,
      tables_used: ['stores'],
      citations: [],
      historyId: 7,
    });
  });

  it('fetches paginated history and summary from .NET API', () => {
    service.getHistory(2, 10).subscribe((page) => {
      expect(page.page).toBe(2);
      expect(page.totalCount).toBe(15);
    });

    const histReq = httpMock.expectOne(`${baseUrl}/api/history?page=2&pageSize=10`);
    expect(histReq.request.method).toBe('GET');
    histReq.flush({ items: [], page: 2, pageSize: 10, totalCount: 15, totalPages: 2 });

    service.getSummary().subscribe((summary) => {
      expect(summary.totalQuestions).toBe(4);
      expect(summary.percentCorrectDisplay).toBe('50%');
    });

    const sumReq = httpMock.expectOne(`${baseUrl}/api/history/summary`);
    expect(sumReq.request.method).toBe('GET');
    sumReq.flush({
      totalQuestions: 4,
      successfulQuestions: 3,
      failedQuestions: 1,
      feedbackCount: 2,
      percentCorrect: 50,
      percentCorrectDisplay: '50%',
      medianResponseTimeMs: 1200,
    });
  });

  it('submits feedback to /api/history/{id}/feedback', () => {
    service
      .submitFeedback(42, { rating: 'wrong', reason: 'wrong_sql' })
      .subscribe((saved) => {
        expect(saved.feedback).toBe('wrong');
        expect(saved.feedbackReason).toBe('wrong_sql');
      });

    const req = httpMock.expectOne(`${baseUrl}/api/history/42/feedback`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ rating: 'wrong', reason: 'wrong_sql' });
    req.flush({
      id: 42,
      createdAtUtc: '2026-12-25T14:56:00Z',
      question: 'Top items?',
      route: 'sql',
      generatedSql: 'SELECT 1;',
      succeeded: true,
      responseTimeMs: 400,
      feedback: 'wrong',
      feedbackReason: 'wrong_sql',
      feedbackAtUtc: '2026-12-25T14:56:05Z',
    });
  });

  it('returns a clear offline message when .NET API is unreachable (status 0)', () => {
    const offlineError = new HttpErrorResponse({ status: 0, statusText: 'Unknown Error' });
    expect(formatApiError(offlineError)).toContain('.NET API');
    expect(formatApiError(offlineError).toLowerCase()).toContain('running');
  });

  it('cleans escaped dollar signs so prices render as $10.49', () => {
    expect(cleanAnswerText('Burger at \\$10.49 and salad at \\$9.79.')).toBe(
      'Burger at $10.49 and salad at $9.79.',
    );
  });
});
