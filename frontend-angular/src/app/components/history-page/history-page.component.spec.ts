import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { N2sqlService } from '../../services/n2sql.service';
import { HistoryPageComponent } from './history-page.component';

describe('HistoryPageComponent', () => {
  let apiSpy: jasmine.SpyObj<N2sqlService>;

  beforeEach(async () => {
    apiSpy = jasmine.createSpyObj<N2sqlService>('N2sqlService', [
      'getSummary',
      'getHistory',
    ]);

    await TestBed.configureTestingModule({
      imports: [HistoryPageComponent],
      providers: [
        provideRouter([]),
        { provide: N2sqlService, useValue: apiSpy },
      ],
    }).compileComponents();
  });

  it('renders summary stats, ratings count, history rows, and paginates', () => {
    apiSpy.getSummary.and.returnValue(
      of({
        totalQuestions: 4,
        successfulQuestions: 3,
        failedQuestions: 1,
        feedbackCount: 2,
        percentCorrect: 50,
        percentCorrectDisplay: '50%',
        medianResponseTimeMs: 2018,
      }),
    );
    apiSpy.getHistory.and.returnValues(
      of({
        items: [
          {
            id: 4,
            createdAtUtc: '2026-12-25T14:56:05Z',
            question: 'Failed query',
            route: 'unknown',
            generatedSql: null,
            succeeded: false,
            responseTimeMs: 12,
            feedback: null,
            feedbackReason: null,
            feedbackAtUtc: null,
          },
          {
            id: 3,
            createdAtUtc: '2026-12-25T14:56:00Z',
            question: 'How many stores are there?',
            route: 'sql',
            generatedSql: 'SELECT COUNT(*) FROM stores;',
            succeeded: true,
            responseTimeMs: 2018,
            feedback: 'wrong',
            feedbackReason: 'wrong_answer',
            feedbackAtUtc: '2026-12-25T14:56:02Z',
          },
        ],
        page: 1,
        pageSize: 10,
        totalCount: 12,
        totalPages: 2,
      }),
      of({
        items: [],
        page: 2,
        pageSize: 10,
        totalCount: 12,
        totalPages: 2,
      }),
    );

    const fixture = TestBed.createComponent(HistoryPageComponent);
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('50%');
    expect(text).toContain('(2 ratings)');
    expect(text).toContain('2,018 ms');
    expect(text).toContain('Failed query');
    expect(text).toContain('SELECT COUNT(*) FROM stores;');
    expect(text).toContain('Feedback: Wrong · Wrong answer');
    expect(text).toContain('Page 1 of 2');

    const timeEl: HTMLElement | null = fixture.nativeElement.querySelector('time');
    expect(timeEl?.getAttribute('datetime')).toBe('2026-12-25T14:56:05Z');

    const buttons: NodeListOf<HTMLButtonElement> =
      fixture.nativeElement.querySelectorAll('.pagination button');
    buttons[1].click(); // Next
    fixture.detectChanges();

    expect(apiSpy.getHistory).toHaveBeenCalledWith(2, 10);
  });

  it('shows Not measured yet and empty state when there is no data', () => {
    apiSpy.getSummary.and.returnValue(
      of({
        totalQuestions: 0,
        successfulQuestions: 0,
        failedQuestions: 0,
        feedbackCount: 0,
        percentCorrect: null,
        percentCorrectDisplay: 'not measured yet',
        medianResponseTimeMs: null,
      }),
    );
    apiSpy.getHistory.and.returnValue(
      of({ items: [], page: 1, pageSize: 10, totalCount: 0, totalPages: 0 }),
    );

    const fixture = TestBed.createComponent(HistoryPageComponent);
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('Not measured yet');
    expect(text).toContain('No questions yet');
  });

  it('shows a clear offline error message when .NET API is off and supports retry', () => {
    apiSpy.getSummary.and.returnValue(
      throwError(() => new HttpErrorResponse({ status: 0, statusText: 'Unknown Error' })),
    );
    apiSpy.getHistory.and.returnValue(
      throwError(() => new HttpErrorResponse({ status: 0, statusText: 'Unknown Error' })),
    );

    const fixture = TestBed.createComponent(HistoryPageComponent);
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('Cannot reach the .NET API');

    const retryBtn: HTMLButtonElement = fixture.nativeElement.querySelector('.btn-retry');
    retryBtn.click();
    expect(apiSpy.getSummary).toHaveBeenCalledTimes(2);
  });
});
