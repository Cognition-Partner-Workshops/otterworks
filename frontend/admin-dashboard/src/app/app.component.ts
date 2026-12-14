import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterOutlet } from '@angular/router';
import { SidebarComponent } from './layout/sidebar/sidebar.component';
import { ToolbarComponent } from './layout/toolbar/toolbar.component';
import { AuthService } from './core/services/auth.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, RouterOutlet, SidebarComponent, ToolbarComponent],
  template: `
    <div class="app-layout" *ngIf="authService.isAuthenticated; else loginView">
      <app-sidebar [(collapsed)]="sidebarCollapsed"></app-sidebar>
      <div class="main-area">
        <div class="concept-banner">
          <span class="concept-tag">Concept demo</span>
          <span>Not affiliated with, endorsed by, or produced by CDW. All people, figures and events shown are fictional.</span>
        </div>
        <app-toolbar></app-toolbar>
        <main class="content" [class.sidebar-collapsed]="sidebarCollapsed">
          <router-outlet></router-outlet>
        </main>
      </div>
    </div>
    <ng-template #loginView>
      <div class="concept-banner login-banner">
        <span class="concept-tag">Concept demo</span>
          <span>Not affiliated with, endorsed by, or produced by CDW. All people, figures and events shown are fictional.</span>
      </div>
      <router-outlet></router-outlet>
    </ng-template>
  `,
  styles: [`
    .app-layout {
      display: flex;
      min-height: 100vh;
    }

    .main-area {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
    }

    .login-banner {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      z-index: 1000;
    }

    .concept-banner {
      min-height: 40px;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 8px 16px;
      background: #cc0000;
      color: #ffffff;
      font-size: 16px;
      font-weight: 600;
      line-height: 1.35;
      text-align: center;
      flex-wrap: wrap;
      gap: 4px 12px;
    }

    .concept-tag {
      flex: 0 0 auto;
      padding: 2px 8px;
      border: 2px solid #ffffff;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.1em;
      text-transform: uppercase;
    }

    .content {
      flex: 1;
      padding: 24px;
      background: #f5f5f5;
      overflow-y: auto;
    }
  `],
})
export class AppComponent {
  sidebarCollapsed = false;

  constructor(public authService: AuthService) {}
}
