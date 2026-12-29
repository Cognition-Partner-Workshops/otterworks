import type { IncomingHttpHeaders } from 'http';
import {
  extractBearerToken,
  verifyAccessToken,
  type AuthenticatedUser,
} from '../middleware/auth';
import {
  deniedStatus,
  documentRoomName,
  parseDocumentRoom,
  type DocumentAccessChecker,
} from '../services/document-access';

export type UpgradeAuthorization =
  | { ok: true; user: AuthenticatedUser; documentRoom: string }
  | { ok: false; status: number; reason: string };

/**
 * Authorizes a y-websocket upgrade: the token must be a valid access token and the
 * room must be `document-<uuid>` for a document the token's user can open.
 */
export async function authorizeYjsUpgrade(
  requestUrl: string | undefined,
  headers: IncomingHttpHeaders,
  jwtSecret: string,
  documentAccess: DocumentAccessChecker,
): Promise<UpgradeAuthorization> {
  const url = new URL(requestUrl || '/', 'http://collab.local');
  const token = url.searchParams.get('token') || extractBearerToken(headers);
  if (!token) return { ok: false, status: 401, reason: 'no token' };

  let user: AuthenticatedUser;
  try {
    user = verifyAccessToken(token, jwtSecret);
  } catch {
    return { ok: false, status: 401, reason: 'invalid token' };
  }

  const documentId = parseDocumentRoom(url.pathname);
  if (!documentId) return { ok: false, status: 403, reason: 'invalid document room' };

  const decision = await documentAccess.check(documentId, user, token);
  if (decision !== 'allowed') {
    return { ok: false, status: deniedStatus(decision), reason: `document ${decision}` };
  }
  return { ok: true, user, documentRoom: documentRoomName(documentId) };
}
