import crypto from 'node:crypto';
import jwt from 'jsonwebtoken';
import type { Socket } from 'socket.io';
import {
  createAuthMiddleware,
  extractUserFromSocket,
  type AuthenticatedSocket,
} from '../middleware/auth';

const jwtSecret = crypto.randomBytes(32).toString('hex');

const mockLogger = {
  info: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
  fatal: jest.fn(),
  trace: jest.fn(),
  child: jest.fn().mockReturnThis(),
  level: 'info',
} as never;

function base64Url(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString('base64url');
}

function makeSocket(opts: { authToken?: string; authorization?: string } = {}): Socket {
  return {
    id: 'socket-1',
    handshake: {
      auth: opts.authToken !== undefined ? { token: opts.authToken } : {},
      headers:
        opts.authorization !== undefined ? { authorization: opts.authorization } : {},
    },
  } as unknown as Socket;
}

function runMiddleware(socket: Socket): Error | undefined {
  const middleware = createAuthMiddleware(jwtSecret, mockLogger);
  const next = jest.fn();
  middleware(socket, next);
  expect(next).toHaveBeenCalledTimes(1);
  return next.mock.calls[0][0];
}

describe('createAuthMiddleware', () => {
  beforeEach(() => jest.clearAllMocks());

  it('rejects a connection with no token', () => {
    const socket = makeSocket();
    const err = runMiddleware(socket);

    expect(err).toBeInstanceOf(Error);
    expect(err?.message).toBe('Authentication required');
    expect((socket as AuthenticatedSocket).user).toBeUndefined();
  });

  it('accepts a valid token from handshake.auth and attaches the user', () => {
    const token = jwt.sign(
      { sub: 'user-1', email: 'a@otterworks.dev', name: 'Alice', roles: ['USER'] },
      jwtSecret,
      { expiresIn: '1h' },
    );
    const socket = makeSocket({ authToken: token });

    expect(runMiddleware(socket)).toBeUndefined();
    expect((socket as AuthenticatedSocket).user).toEqual({
      userId: 'user-1',
      email: 'a@otterworks.dev',
      displayName: 'Alice',
      roles: ['USER'],
    });
  });

  it('accepts a valid bearer token from the Authorization header', () => {
    const token = jwt.sign({ sub: 'user-2' }, jwtSecret, { expiresIn: '1h' });
    const socket = makeSocket({ authorization: `Bearer ${token}` });

    expect(runMiddleware(socket)).toBeUndefined();
    expect((socket as AuthenticatedSocket).user?.userId).toBe('user-2');
  });

  it('falls back to display_name, then Anonymous, and defaults email/roles', () => {
    const withDisplayName = makeSocket({
      authToken: jwt.sign({ sub: 'u3', display_name: 'Bob' }, jwtSecret, {
        expiresIn: '1h',
      }),
    });
    runMiddleware(withDisplayName);
    expect((withDisplayName as AuthenticatedSocket).user?.displayName).toBe('Bob');

    const bare = makeSocket({
      authToken: jwt.sign({ sub: 'u4' }, jwtSecret, { expiresIn: '1h' }),
    });
    runMiddleware(bare);
    expect((bare as AuthenticatedSocket).user).toEqual({
      userId: 'u4',
      email: '',
      displayName: 'Anonymous',
      roles: [],
    });
  });

  it('rejects a token signed with a different secret', () => {
    const otherSecret = crypto.randomBytes(32).toString('hex');
    const token = jwt.sign({ sub: 'attacker' }, otherSecret, { expiresIn: '1h' });
    const socket = makeSocket({ authToken: token });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
    expect((socket as AuthenticatedSocket).user).toBeUndefined();
  });

  it('rejects an expired token', () => {
    const token = jwt.sign(
      { sub: 'user-1', exp: Math.floor(Date.now() / 1000) - 60 },
      jwtSecret,
    );
    const socket = makeSocket({ authToken: token });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
  });

  it('rejects an unsigned alg=none token', () => {
    const token = `${base64Url({ alg: 'none', typ: 'JWT' })}.${base64Url({ sub: 'admin' })}.`;
    const socket = makeSocket({ authToken: token });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
    expect((socket as AuthenticatedSocket).user).toBeUndefined();
  });

  it('rejects a token whose payload was tampered with after signing', () => {
    const token = jwt.sign({ sub: 'user-1', roles: ['USER'] }, jwtSecret, {
      expiresIn: '1h',
    });
    const [header, , signature] = token.split('.');
    const forged = `${header}.${base64Url({ sub: 'user-1', roles: ['ADMIN'] })}.${signature}`;
    const socket = makeSocket({ authToken: forged });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
  });

  it('rejects a malformed token', () => {
    const socket = makeSocket({ authToken: 'not-a-jwt' });
    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
  });
});

describe('extractUserFromSocket', () => {
  it('returns the authenticated user when present', () => {
    const socket = makeSocket() as AuthenticatedSocket;
    socket.user = { userId: 'u1', email: 'e', displayName: 'd', roles: ['USER'] };
    expect(extractUserFromSocket(socket)).toBe(socket.user);
  });

  it('returns an anonymous identity scoped to the socket id otherwise', () => {
    expect(extractUserFromSocket(makeSocket())).toEqual({
      userId: 'anon-socket-1',
      email: '',
      displayName: 'Anonymous',
      roles: [],
    });
  });
});
