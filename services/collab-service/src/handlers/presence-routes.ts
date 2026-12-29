import { Router, type Request } from 'express';
import rateLimit from 'express-rate-limit';
import type { Logger } from 'pino';
import {
  createHttpAuthMiddleware,
  extractBearerToken,
  isAdmin,
  verifyAccessToken,
  type HttpAuthLocals,
} from '../middleware/auth';
import { deniedStatus, type DocumentAccessChecker } from '../services/document-access';
import type { PresenceHandler } from './presence';

export interface PresenceRouteDeps {
  presenceHandler: PresenceHandler;
  documentAccess: DocumentAccessChecker;
  jwtSecret: string;
  logger: Logger;
  /** Per-user request budget; each request may fan out to document-service. */
  rateLimit?: { windowMs: number; limit: number };
}

// Budget per verified user so callers behind the gateway don't share one IP bucket.
function rateLimitKey(req: Request, jwtSecret: string): string {
  const token = extractBearerToken(req.headers);
  if (token) {
    try {
      return `user:${verifyAccessToken(token, jwtSecret).userId}`;
    } catch {
      // fall through to the client address
    }
  }
  return `ip:${req.ip ?? 'unknown'}`;
}

/** Routes mounted under /api/v1/collab. */
export function createPresenceRouter(deps: PresenceRouteDeps): Router {
  const { presenceHandler, documentAccess, jwtSecret, logger } = deps;
  const { windowMs, limit } = deps.rateLimit ?? { windowMs: 60_000, limit: 120 };
  const router = Router();
  router.use(
    rateLimit({
      windowMs,
      limit,
      standardHeaders: 'draft-7',
      legacyHeaders: false,
      keyGenerator: (req) => rateLimitKey(req, jwtSecret),
      message: { error: 'Too many requests' },
    }),
  );
  router.use(createHttpAuthMiddleware(jwtSecret, logger));

  // Presence for one document: only for callers who can open the document
  router.get('/documents/:id/presence', async (req, res) => {
    const { user, accessToken } = res.locals as HttpAuthLocals;
    const decision = await documentAccess.check(req.params.id, user, accessToken);
    if (decision !== 'allowed') {
      res.status(deniedStatus(decision)).json({ error: 'Access denied' });
      return;
    }
    res.json(presenceHandler.getDocumentPresence(req.params.id));
  });

  // Active documents: admins see every room, other users only rooms they can open
  router.get('/documents', async (_req, res) => {
    const { user, accessToken } = res.locals as HttpAuthLocals;
    const activeDocuments = presenceHandler.getActiveDocuments();
    let visible = activeDocuments;
    if (!isAdmin(user)) {
      const decisions = await Promise.all(
        activeDocuments.map((doc) =>
          documentAccess.check(doc.documentId, user, accessToken),
        ),
      );
      visible = activeDocuments.filter((_doc, i) => decisions[i] === 'allowed');
    }
    res.json({ documents: visible, count: visible.length });
  });

  return router;
}
