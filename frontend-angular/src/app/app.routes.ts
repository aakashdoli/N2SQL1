import { Routes } from '@angular/router';

import { ChatPageComponent } from './components/chat-page/chat-page.component';
import { HistoryPageComponent } from './components/history-page/history-page.component';

export const routes: Routes = [
  { path: '', redirectTo: 'chat', pathMatch: 'full' },
  { path: 'chat', component: ChatPageComponent, title: 'Chat — N2SQL' },
  { path: 'history', component: HistoryPageComponent, title: 'History — N2SQL' },
  { path: '**', redirectTo: 'chat' },
];
