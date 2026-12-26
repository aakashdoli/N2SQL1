import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { AppComponent } from './app.component';
import { ChatStateService } from './services/chat-state.service';
import { N2sqlService } from './services/n2sql.service';

describe('AppComponent connection status', () => {
  let apiSpy: jasmine.SpyObj<N2sqlService>;

  beforeEach(async () => {
    apiSpy = jasmine.createSpyObj<N2sqlService>('N2sqlService', [
      'getHealthz',
      'getStatus',
    ]);

    await TestBed.configureTestingModule({
      imports: [AppComponent],
      providers: [
        provideRouter([]),
        { provide: N2sqlService, useValue: apiSpy },
      ],
    }).compileComponents();
  });

  it('shows "Connected" when /healthz and /api/status both succeed', () => {
    apiSpy.getHealthz.and.returnValue(of({ status: 'ok' }));
    apiSpy.getStatus.and.returnValue(
      of({ status: 'ok', database: 'pension.db', tables: ['customers'], documents: [] }),
    );

    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();

    const state = TestBed.inject(ChatStateService);
    expect(state.connectionState()).toBe('connected');
    expect(fixture.nativeElement.querySelector('.status-text')?.textContent?.trim()).toBe(
      'Connected',
    );
  });

  it('shows "AI service offline" when /healthz succeeds but /api/status fails', () => {
    apiSpy.getHealthz.and.returnValue(of({ status: 'ok' }));
    apiSpy.getStatus.and.returnValue(
      throwError(
        () =>
          new HttpErrorResponse({
            status: 502,
            error: { error: 'The AI service is currently unavailable.' },
          }),
      ),
    );

    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();

    const state = TestBed.inject(ChatStateService);
    expect(state.connectionState()).toBe('ai_offline');
    expect(fixture.nativeElement.querySelector('.status-text')?.textContent?.trim()).toBe(
      'AI service offline',
    );
  });

  it('shows ".NET API offline" when /healthz fails', () => {
    apiSpy.getHealthz.and.returnValue(
      throwError(() => new HttpErrorResponse({ status: 0, statusText: 'Unknown Error' })),
    );

    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();

    const state = TestBed.inject(ChatStateService);
    expect(state.connectionState()).toBe('dotnet_offline');
    expect(apiSpy.getStatus).not.toHaveBeenCalled();
    expect(fixture.nativeElement.querySelector('.status-text')?.textContent?.trim()).toBe(
      '.NET API offline',
    );
  });
});
