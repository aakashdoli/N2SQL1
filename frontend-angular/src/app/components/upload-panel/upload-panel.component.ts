import { CommonModule } from '@angular/common';
import { Component, ElementRef, ViewChild, inject, signal } from '@angular/core';

import { ChatStateService } from '../../services/chat-state.service';
import { N2sqlService, formatApiError } from '../../services/n2sql.service';

@Component({
  selector: 'app-upload-panel',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './upload-panel.component.html',
  styleUrl: './upload-panel.component.css',
})
export class UploadPanelComponent {
  private readonly api = inject(N2sqlService);
  readonly state = inject(ChatStateService);

  @ViewChild('dbFileInput') dbFileInput?: ElementRef<HTMLInputElement>;
  @ViewChild('pdfFileInput') pdfFileInput?: ElementRef<HTMLInputElement>;

  readonly uploadingDb = signal(false);
  readonly uploadingPdf = signal(false);
  readonly notice = signal<string | null>(null);
  readonly noticeError = signal<string | null>(null);

  triggerDbPicker(): void {
    this.dbFileInput?.nativeElement.click();
  }

  triggerPdfPicker(): void {
    this.pdfFileInput?.nativeElement.click();
  }

  onDatabaseSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;

    const stem = file.name.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_]/g, '_');
    const safeTable = /^[A-Za-z_]/.test(stem)
      ? stem.slice(0, 64)
      : `data_${stem.slice(0, 58)}`;

    this.uploadingDb.set(true);
    this.notice.set(null);
    this.noticeError.set(null);

    this.api.uploadDatabase(file, safeTable).subscribe({
      next: (res) => {
        const rowsInfo =
          typeof res.rows_loaded === 'number'
            ? ` (${res.rows_loaded.toLocaleString()} rows)`
            : '';
        this.notice.set(
          `Loaded ${res.database} — ${res.tables.length} table${res.tables.length === 1 ? '' : 's'}${rowsInfo}.`,
        );
        this.uploadingDb.set(false);
        this.state.refreshStatus();
        input.value = '';
      },
      error: (err) => {
        this.noticeError.set(formatApiError(err, 'Database upload failed.'));
        this.uploadingDb.set(false);
        input.value = '';
      },
    });
  }

  removeDatabase(): void {
    this.notice.set(null);
    this.noticeError.set(null);
    this.api.deleteDatabase().subscribe({
      next: () => {
        this.notice.set('Database unloaded.');
        this.state.refreshStatus();
      },
      error: (err) => {
        this.noticeError.set(formatApiError(err, 'Could not remove database.'));
      },
    });
  }

  onPdfSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;

    this.uploadingPdf.set(true);
    this.notice.set(null);
    this.noticeError.set(null);

    this.api.uploadPdf(file, true).subscribe({
      next: (res) => {
        this.notice.set(
          `Indexed ${res.source} (${res.chunks_indexed} chunk${res.chunks_indexed === 1 ? '' : 's'}).`,
        );
        this.uploadingPdf.set(false);
        this.state.refreshStatus();
        input.value = '';
      },
      error: (err) => {
        this.noticeError.set(formatApiError(err, 'PDF upload failed.'));
        this.uploadingPdf.set(false);
        input.value = '';
      },
    });
  }

  removePdf(sourceName: string): void {
    this.notice.set(null);
    this.noticeError.set(null);
    this.api.deletePdf(sourceName).subscribe({
      next: () => {
        this.notice.set(`Removed ${sourceName}.`);
        this.state.refreshStatus();
      },
      error: (err) => {
        this.noticeError.set(formatApiError(err, 'Could not remove PDF.'));
      },
    });
  }
}
