import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';

import { ChatStateService } from '../../services/chat-state.service';
import { N2sqlService } from '../../services/n2sql.service';
import { ChatPageComponent } from './chat-page.component';

describe('ChatPageComponent', () => {
  let apiSpy: jasmine.SpyObj<N2sqlService>;
  let state: ChatStateService;

  beforeEach(async () => {
    apiSpy = jasmine.createSpyObj<N2sqlService>('N2sqlService', [
      'getHealthz',
      'getStatus',
      'sendChat',
      'submitFeedback',
      'uploadPdf',
      'deletePdf',
      'uploadDatabase',
      'deleteDatabase',
    ]);
    apiSpy.getHealthz.and.returnValue(of({ status: 'ok' }));
    apiSpy.getStatus.and.returnValue(
      of({ status: 'ok', database: 'enterprise.db', tables: ['stores'], documents: [] }),
    );

    await TestBed.configureTestingModule({
      imports: [ChatPageComponent],
      providers: [{ provide: N2sqlService, useValue: apiSpy }],
    }).compileComponents();

    state = TestBed.inject(ChatStateService);
    state.clearMessages();
  });

  it('shows answer with clean $10.49 price, SQL, table, and saves Correct feedback', () => {
    apiSpy.sendChat.and.returnValue(
      of({
        route: 'sql',
        confidence: 1,
        reason: 'SQL',
        answer: 'Top item is Burger at \\$10.49.',
        sql: 'SELECT item_name, price_usd FROM menu_items LIMIT 1;',
        columns: ['item_name', 'price_usd'],
        rows: [{ item_name: 'Burger', price_usd: 10.49 }],
        row_count: 1,
        tables_used: ['menu_items'],
        citations: [],
        historyId: 11,
      }),
    );
    apiSpy.submitFeedback.and.returnValue(
      of({
        id: 11,
        createdAtUtc: '2026-12-25T14:56:00Z',
        question: 'Top item?',
        route: 'sql',
        generatedSql: 'SELECT item_name, price_usd FROM menu_items LIMIT 1;',
        succeeded: true,
        responseTimeMs: 300,
        feedback: 'correct',
        feedbackReason: null,
        feedbackAtUtc: '2026-12-25T14:56:02Z',
      }),
    );

    const fixture = TestBed.createComponent(ChatPageComponent);
    fixture.detectChanges();

    state.draftQuestion.set('Top item?');
    fixture.componentInstance.sendMessage();
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent as string;
    expect(text).toContain('Burger at $10.49.');
    expect(text).not.toContain('\\$10.49');
    expect(text).toContain('Is this answer correct?');
    expect(text).toContain('SELECT item_name, price_usd FROM menu_items LIMIT 1;');

    const correctBtn: HTMLButtonElement | null =
      fixture.nativeElement.querySelector('.btn-correct');
    expect(correctBtn).not.toBeNull();
    correctBtn!.click();
    fixture.detectChanges();

    expect(apiSpy.submitFeedback).toHaveBeenCalledWith(11, { rating: 'correct' });
    expect(fixture.nativeElement.textContent).toContain('Saved: Correct');
  });

  it('opens wrong reason list and saves chosen reason', () => {
    apiSpy.sendChat.and.returnValue(
      of({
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
        historyId: 12,
      }),
    );
    apiSpy.submitFeedback.and.returnValue(
      of({
        id: 12,
        createdAtUtc: '2026-12-25T14:56:00Z',
        question: 'How many stores?',
        route: 'sql',
        generatedSql: 'SELECT COUNT(*) FROM stores;',
        succeeded: true,
        responseTimeMs: 250,
        feedback: 'wrong',
        feedbackReason: 'wrong_sql',
        feedbackAtUtc: '2026-12-25T14:56:05Z',
      }),
    );

    const fixture = TestBed.createComponent(ChatPageComponent);
    fixture.detectChanges();

    state.draftQuestion.set('How many stores?');
    fixture.componentInstance.sendMessage();
    fixture.detectChanges();

    const wrongBtn: HTMLButtonElement = fixture.nativeElement.querySelector('.btn-wrong');
    wrongBtn.click();
    fixture.detectChanges();

    const reasonChips: NodeListOf<HTMLButtonElement> =
      fixture.nativeElement.querySelectorAll('.reason-chip');
    expect(reasonChips.length).toBe(5);
    reasonChips[0].click(); // Wrong SQL
    fixture.detectChanges();

    const saveBtn: HTMLButtonElement = fixture.nativeElement.querySelector('.btn-submit-wrong');
    saveBtn.click();
    fixture.detectChanges();

    expect(apiSpy.submitFeedback).toHaveBeenCalledWith(12, {
      rating: 'wrong',
      reason: 'wrong_sql',
    });
    expect(fixture.nativeElement.textContent).toContain('Saved: Wrong (Wrong SQL)');
  });

  it('hides feedback buttons on failed answers and answers without historyId', () => {
    apiSpy.sendChat.and.returnValues(
      throwError(() => new HttpErrorResponse({ status: 502, error: { error: 'AI service unavailable.' } })),
      of({
        route: 'sql',
        confidence: 1,
        reason: 'SQL',
        answer: 'Answer without history ID.',
        sql: 'SELECT 1;',
        columns: [],
        rows: [],
        row_count: 0,
        tables_used: [],
        citations: [],
        historyId: null,
      }),
    );

    const fixture = TestBed.createComponent(ChatPageComponent);
    fixture.detectChanges();

    state.draftQuestion.set('Failing question');
    fixture.componentInstance.sendMessage();
    fixture.detectChanges();

    state.draftQuestion.set('Unsaved question');
    fixture.componentInstance.sendMessage();
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelectorAll('.feedback-bar').length).toBe(0);
    expect(fixture.nativeElement.textContent).toContain('AI service unavailable.');
    expect(fixture.nativeElement.textContent).toContain('Answer without history ID.');
  });

  it('keeps chat messages when component is destroyed and re-created', () => {
    state.addMessage({ role: 'user', text: 'Persisted question' });
    state.addMessage({ role: 'assistant', text: 'Persisted answer', historyId: 5 });

    const firstFixture = TestBed.createComponent(ChatPageComponent);
    firstFixture.detectChanges();
    firstFixture.destroy();

    const secondFixture = TestBed.createComponent(ChatPageComponent);
    secondFixture.detectChanges();

    const text = secondFixture.nativeElement.textContent as string;
    expect(text).toContain('Persisted question');
    expect(text).toContain('Persisted answer');
  });

  it('shows pension samples for pension.db, restaurant samples for enterprise.db, and none for uploaded files', () => {
    const fixture = TestBed.createComponent(ChatPageComponent);

    state.status.set({ status: 'ok', database: 'pension.db', tables: ['customers'], documents: [] });
    fixture.detectChanges();
    let chips: NodeListOf<HTMLButtonElement> =
      fixture.nativeElement.querySelectorAll('.sample-chip');
    expect(chips.length).toBe(3);
    expect(chips[0].textContent).toContain('pension plan');

    state.status.set({ status: 'ok', database: 'enterprise.db', tables: ['stores'], documents: [] });
    fixture.detectChanges();
    chips = fixture.nativeElement.querySelectorAll('.sample-chip');
    expect(chips.length).toBe(3);
    expect(chips[0].textContent).toContain('stores');

    state.status.set({ status: 'ok', database: 'uploaded_sales.csv', tables: ['sales'], documents: [] });
    fixture.detectChanges();
    chips = fixture.nativeElement.querySelectorAll('.sample-chip');
    expect(chips.length).toBe(0);
  });
});
