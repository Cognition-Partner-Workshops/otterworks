import type { Logger } from 'pino';
import type { AuthenticatedUser } from '../middleware/auth';

export type AccessDecision =
  | 'allowed'
  | 'invalid'
  | 'unauthenticated'
  | 'forbidden'
  | 'not_found'
  | 'unavailable';

export interface DocumentAccessChecker {
  check(
    documentId: string,
    user: AuthenticatedUser,
    token: string,
  ): Promise<AccessDecision>;
}

export interface DocumentAccessOptions {
  baseUrl: string;
  timeoutMs: number;
  cacheTtlMs: number;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ROOM_PREFIX = 'document-';

export function isValidDocumentId(documentId: unknown): documentId is string {
  return typeof documentId === 'string' && UUID_RE.test(documentId);
}

/**
 * Extracts the document ID from a y-websocket request path whose last segment is
 * `document-<uuid>`. Returns null for anything else.
 */
export function parseDocumentRoom(pathname: string): string | null {
  const segment = pathname.split('/').pop() ?? '';
  if (!segment.startsWith(ROOM_PREFIX)) return null;
  const documentId = segment.slice(ROOM_PREFIX.length);
  return isValidDocumentId(documentId) ? documentId.toLowerCase() : null;
}

export function documentRoomName(documentId: string): string {
  return `${ROOM_PREFIX}${documentId.toLowerCase()}`;
}

/** HTTP status to send for a denied decision; nonexistent and malformed IDs look forbidden. */
export function deniedStatus(decision: Exclude<AccessDecision, 'allowed'>): number {
  switch (decision) {
    case 'unauthenticated':
      return 401;
    case 'unavailable':
      return 503;
    default:
      return 403;
  }
}

/**
 * Asks document-service whether the caller may open a document. document-service
 * authenticates the forwarded token itself and enforces ownership, so a 200 is the
 * only answer that grants access; every other outcome fails closed.
 */
export class DocumentAccessService implements DocumentAccessChecker {
  private cache = new Map<string, number>();

  constructor(
    private options: DocumentAccessOptions,
    private logger: Logger,
  ) {}

  async check(
    documentId: string,
    user: AuthenticatedUser,
    token: string,
  ): Promise<AccessDecision> {
    if (!isValidDocumentId(documentId)) return 'invalid';
    const normalizedId = documentId.toLowerCase();

    const cacheKey = `${user.userId}:${normalizedId}`;
    const expiresAt = this.cache.get(cacheKey);
    if (expiresAt !== undefined) {
      if (expiresAt > Date.now()) return 'allowed';
      this.cache.delete(cacheKey);
    }

    const url = `${this.options.baseUrl.replace(/\/+$/, '')}/api/v1/documents/${normalizedId}`;
    let status: number;
    try {
      const response = await fetch(url, {
        method: 'GET',
        headers: {
          Authorization: `Bearer ${token}`,
          'X-User-ID': user.userId,
          Accept: 'application/json',
        },
        signal: AbortSignal.timeout(this.options.timeoutMs),
      });
      status = response.status;
      await response.body?.cancel();
    } catch (err) {
      this.logger.error(
        { err, documentId: normalizedId, userId: user.userId },
        'document_access_check_failed',
      );
      return 'unavailable';
    }

    const decision = decisionForStatus(status);
    if (decision === 'allowed' && this.options.cacheTtlMs > 0) {
      this.cache.set(cacheKey, Date.now() + this.options.cacheTtlMs);
    }
    if (decision !== 'allowed') {
      this.logger.warn(
        { documentId: normalizedId, userId: user.userId, status, decision },
        'document_access_denied',
      );
    }
    return decision;
  }
}

function decisionForStatus(status: number): AccessDecision {
  if (status >= 200 && status < 300) return 'allowed';
  if (status === 401) return 'unauthenticated';
  if (status === 403) return 'forbidden';
  if (status === 404 || status === 422) return 'not_found';
  return 'unavailable';
}
