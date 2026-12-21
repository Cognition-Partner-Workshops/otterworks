import type { Logger } from 'pino';

export interface CursorPosition {
  index: number;
  length: number;
}

export interface UserAwareness {
  userId: string;
  displayName: string;
  email: string;
  color: string;
  cursor: CursorPosition | null;
  selection: CursorPosition | null;
  isTyping: boolean;
  lastActive: number;
}

export interface AwarenessState {
  documentId: string;
  users: Map<string, UserAwareness>;
}

const USER_COLORS = [
  '#FF6B6B',
  '#4ECDC4',
  '#45B7D1',
  '#96CEB4',
  '#FFEAA7',
  '#DDA0DD',
  '#98D8C8',
  '#F7DC6F',
  '#BB8FCE',
  '#85C1E9',
  '#F0B27A',
  '#82E0AA',
  '#F1948A',
  '#85929E',
  '#73C6B6',
  '#E59866',
  '#AED6F1',
  '#D7BDE2',
  '#A3E4D7',
  '#FAD7A0',
];

export class AwarenessService {
  private states: Map<string, AwarenessState> = new Map();
  private socketToDocument: Map<string, { documentId: string; userId: string }> =
    new Map();
  private colorIndex = 0;
  private logger: Logger;

  constructor(logger: Logger) {
    this.logger = logger;
  }

  private assignColor(): string {
    const color = USER_COLORS[this.colorIndex % USER_COLORS.length];
    this.colorIndex++;
    return color;
  }

  addUser(
    documentId: string,
    socketId: string,
    userId: string,
    displayName: string,
    email: string,
  ): UserAwareness {
    let state = this.states.get(documentId);
    if (!state) {
      state = { documentId, users: new Map() };
      this.states.set(documentId, state);
    }

    let existingColor: string | undefined;
    for (const existing of state.users.values()) {
      if (existing.userId === userId) {
        existingColor = existing.color;
        break;
      }
    }

    const awareness: UserAwareness = {
      userId,
      displayName,
      email,
      color: existingColor ?? this.assignColor(),
      cursor: null,
      selection: null,
      isTyping: false,
      lastActive: Date.now(),
    };

    // If this socket was already in another document, clean up the old mapping
    const oldMapping = this.socketToDocument.get(socketId);
    if (oldMapping && oldMapping.documentId !== documentId) {
      const oldState = this.states.get(oldMapping.documentId);
      if (oldState) {
        oldState.users.delete(socketId);
        if (oldState.users.size === 0) {
          this.states.delete(oldMapping.documentId);
        }
      }
      this.logger.debug(
        { oldDocumentId: oldMapping.documentId, newDocumentId: documentId, socketId },
        'awareness_socket_moved_documents',
      );
    }

    state.users.set(socketId, awareness);
    this.socketToDocument.set(socketId, { documentId, userId });

    this.logger.debug({ documentId, socketId, userId }, 'awareness_user_added');

    return awareness;
  }

  removeUser(socketId: string): { documentId: string; userId: string } | null {
    const mapping = this.socketToDocument.get(socketId);
    if (!mapping) return null;

    const state = this.states.get(mapping.documentId);
    if (state) {
      state.users.delete(socketId);
      if (state.users.size === 0) {
        this.states.delete(mapping.documentId);
      }
    }

    this.socketToDocument.delete(socketId);

    this.logger.debug(
      { documentId: mapping.documentId, socketId, userId: mapping.userId },
      'awareness_user_removed',
    );

    return mapping;
  }

  updateCursor(
    socketId: string,
    cursor: CursorPosition | null,
    selection: CursorPosition | null,
  ): UserAwareness | null {
    const mapping = this.socketToDocument.get(socketId);
    if (!mapping) return null;

    const state = this.states.get(mapping.documentId);
    if (!state) return null;

    const awareness = state.users.get(socketId);
    if (!awareness) return null;

    awareness.cursor = cursor;
    awareness.selection = selection;
    awareness.lastActive = Date.now();

    return awareness;
  }

  setTyping(socketId: string, isTyping: boolean): UserAwareness | null {
    const mapping = this.socketToDocument.get(socketId);
    if (!mapping) return null;

    const state = this.states.get(mapping.documentId);
    if (!state) return null;

    const awareness = state.users.get(socketId);
    if (!awareness) return null;

    awareness.isTyping = isTyping;
    awareness.lastActive = Date.now();

    return awareness;
  }

  hasUser(documentId: string, userId: string): boolean {
    const state = this.states.get(documentId);
    if (!state) return false;
    for (const awareness of state.users.values()) {
      if (awareness.userId === userId) {
        return true;
      }
    }
    return false;
  }

  getUserSocketCount(documentId: string, userId: string): number {
    const state = this.states.get(documentId);
    if (!state) return 0;
    let count = 0;
    for (const awareness of state.users.values()) {
      if (awareness.userId === userId) {
        count++;
      }
    }
    return count;
  }

  getDocumentUsers(documentId: string): UserAwareness[] {
    const state = this.states.get(documentId);
    if (!state) return [];

    const byUser = new Map<string, UserAwareness>();
    for (const entry of state.users.values()) {
      const existing = byUser.get(entry.userId);
      if (!existing) {
        byUser.set(entry.userId, entry);
      } else {
        const useIncoming = entry.lastActive >= existing.lastActive;
        byUser.set(entry.userId, {
          userId: existing.userId,
          displayName: useIncoming ? entry.displayName : existing.displayName,
          email: useIncoming ? entry.email : existing.email,
          color: existing.color,
          cursor: useIncoming ? entry.cursor : existing.cursor,
          selection: useIncoming ? entry.selection : existing.selection,
          isTyping: existing.isTyping || entry.isTyping,
          lastActive: Math.max(existing.lastActive, entry.lastActive),
        });
      }
    }

    return Array.from(byUser.values());
  }

  getDocumentUserCount(documentId: string): number {
    const state = this.states.get(documentId);
    if (!state) return 0;
    const uniqueUsers = new Set<string>();
    for (const awareness of state.users.values()) {
      uniqueUsers.add(awareness.userId);
    }
    return uniqueUsers.size;
  }

  getTotalUniqueUserCount(): number {
    const uniqueUsers = new Set<string>();
    for (const state of this.states.values()) {
      for (const awareness of state.users.values()) {
        uniqueUsers.add(awareness.userId);
      }
    }
    return uniqueUsers.size;
  }

  getUserDocument(socketId: string): string | null {
    const mapping = this.socketToDocument.get(socketId);
    return mapping?.documentId || null;
  }

  getActiveDocumentIds(): string[] {
    return Array.from(this.states.keys());
  }

  refreshActivity(socketId: string): boolean {
    const mapping = this.socketToDocument.get(socketId);
    if (!mapping) return false;

    const state = this.states.get(mapping.documentId);
    if (!state) return false;

    const awareness = state.users.get(socketId);
    if (!awareness) return false;

    awareness.lastActive = Date.now();
    return true;
  }

  cleanupStaleUsers(
    maxIdleMs: number,
  ): Array<{ socketId: string; documentId: string; userId: string }> {
    const removed: Array<{ socketId: string; documentId: string; userId: string }> = [];
    const now = Date.now();

    for (const [documentId, state] of this.states) {
      for (const [socketId, awareness] of state.users) {
        if (now - awareness.lastActive > maxIdleMs) {
          state.users.delete(socketId);
          this.socketToDocument.delete(socketId);
          removed.push({ socketId, documentId, userId: awareness.userId });
        }
      }
      if (state.users.size === 0) {
        this.states.delete(documentId);
      }
    }

    if (removed.length > 0) {
      this.logger.info({ count: removed.length }, 'awareness_stale_users_cleaned');
    }

    return removed;
  }
}
