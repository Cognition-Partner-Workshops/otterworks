import jwt from 'jsonwebtoken';
import type { IncomingHttpHeaders } from 'http';
import type { Request, Response, NextFunction } from 'express';
import type { Socket } from 'socket.io';
import type { ExtendedError } from 'socket.io/dist/namespace';
import type { Logger } from 'pino';

export interface AuthenticatedUser {
  userId: string;
  email: string;
  displayName: string;
  roles: string[];
}

export interface AuthenticatedSocket extends Socket {
  user?: AuthenticatedUser;
  accessToken?: string;
}

export interface HttpAuthLocals {
  user: AuthenticatedUser;
  accessToken: string;
}

interface JwtPayload {
  sub?: string;
  user_id?: string;
  email?: string;
  name?: string;
  display_name?: string;
  roles?: string[];
  type?: string;
  iat?: number;
  exp?: number;
}

const ADMIN_ROLES = new Set(['ADMIN', 'ROLE_ADMIN']);

export function extractBearerToken(headers: IncomingHttpHeaders): string | undefined {
  const header = headers.authorization;
  if (!header || !header.startsWith('Bearer ')) return undefined;
  const token = header.slice('Bearer '.length).trim();
  return token || undefined;
}

/** Verifies an access token and returns the user it identifies; throws if invalid. */
export function verifyAccessToken(token: string, jwtSecret: string): AuthenticatedUser {
  const decoded = jwt.verify(token, jwtSecret) as JwtPayload | string;
  if (typeof decoded !== 'object' || decoded === null) {
    throw new Error('Invalid token payload');
  }
  if (decoded.type && decoded.type !== 'access') {
    throw new Error('Not an access token');
  }
  const userId = decoded.sub || decoded.user_id;
  if (!userId) {
    throw new Error('Token has no subject');
  }
  return {
    userId: String(userId),
    email: decoded.email || '',
    displayName: decoded.name || decoded.display_name || 'Anonymous',
    roles: Array.isArray(decoded.roles) ? decoded.roles.map(String) : [],
  };
}

export function isAdmin(user: AuthenticatedUser): boolean {
  return user.roles.some((role) => ADMIN_ROLES.has(role.toUpperCase()));
}

export function createAuthMiddleware(jwtSecret: string, logger: Logger) {
  return (socket: Socket, next: (err?: ExtendedError) => void): void => {
    const token =
      socket.handshake.auth?.token || extractBearerToken(socket.handshake.headers);

    if (!token) {
      logger.warn({ socketId: socket.id }, 'connection_rejected: no token provided');
      next(new Error('Authentication required'));
      return;
    }

    try {
      const user = verifyAccessToken(token, jwtSecret);
      (socket as AuthenticatedSocket).user = user;
      (socket as AuthenticatedSocket).accessToken = token;

      logger.debug(
        { socketId: socket.id, userId: user.userId },
        'connection_authenticated',
      );
      next();
    } catch (err) {
      logger.warn(
        { socketId: socket.id, error: (err as Error).message },
        'connection_rejected: invalid token',
      );
      next(new Error('Invalid or expired token'));
    }
  };
}

/** Express middleware: requires a valid bearer access token and exposes it on res.locals. */
export function createHttpAuthMiddleware(jwtSecret: string, logger: Logger) {
  return (req: Request, res: Response, next: NextFunction): void => {
    const token = extractBearerToken(req.headers);
    if (!token) {
      res.status(401).json({ error: 'Authentication required' });
      return;
    }
    try {
      const locals: HttpAuthLocals = {
        user: verifyAccessToken(token, jwtSecret),
        accessToken: token,
      };
      Object.assign(res.locals, locals);
      next();
    } catch (err) {
      logger.warn(
        { path: req.path, error: (err as Error).message },
        'http_request_rejected',
      );
      res.status(401).json({ error: 'Invalid or expired token' });
    }
  };
}

export function extractUserFromSocket(socket: Socket): AuthenticatedUser {
  const authSocket = socket as AuthenticatedSocket;
  return (
    authSocket.user || {
      userId: `anon-${socket.id}`,
      email: '',
      displayName: 'Anonymous',
      roles: [],
    }
  );
}
