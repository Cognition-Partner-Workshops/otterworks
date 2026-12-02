import { randomBytes } from 'node:crypto';
import jwt from 'jsonwebtoken';
import type { Socket } from 'socket.io';
import {
  createAuthMiddleware,
  extractUserFromSocket,
  type AuthenticatedSocket,
} from '../middleware/auth';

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

const jwtSecret = randomBytes(32).toString('hex');

function makeSocket(
  opts: { authToken?: string; authorization?: string; id?: string } = {},
): Socket {
  return {
    id: opts.id ?? 'socket-1',
    handshake: {
      auth: opts.authToken !== undefined ? { token: opts.authToken } : {},
      headers:
        opts.authorization !== undefined ? { authorization: opts.authorization } : {},
    },
  } as unknown as Socket;
}

function runMiddleware(socket: Socket): Error | undefined {
  const next = jest.fn();
  createAuthMiddleware(jwtSecret, mockLogger)(socket, next);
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
      { sub: 'user-1', email: 'alice@test.com', name: 'Alice', roles: ['USER'] },
      jwtSecret,
      { expiresIn: '1h' },
    );
    const socket = makeSocket({ authToken: token });

    expect(runMiddleware(socket)).toBeUndefined();
    expect((socket as AuthenticatedSocket).user).toEqual({
      userId: 'user-1',
      email: 'alice@test.com',
      displayName: 'Alice',
      roles: ['USER'],
    });
  });

  it('falls back to the Authorization bearer header', () => {
    const token = jwt.sign({ sub: 'user-2' }, jwtSecret, { expiresIn: '1h' });
    const socket = makeSocket({ authorization: `Bearer ${token}` });

    expect(runMiddleware(socket)).toBeUndefined();
    expect((socket as AuthenticatedSocket).user?.userId).toBe('user-2');
  });

  it('prefers handshake.auth.token over the Authorization header', () => {
    const authToken = jwt.sign({ sub: 'from-auth' }, jwtSecret);
    const headerToken = jwt.sign({ sub: 'from-header' }, jwtSecret);
    const socket = makeSocket({ authToken, authorization: `Bearer ${headerToken}` });

    expect(runMiddleware(socket)).toBeUndefined();
    expect((socket as AuthenticatedSocket).user?.userId).toBe('from-auth');
  });

  it('uses display_name and safe defaults when optional claims are missing', () => {
    const token = jwt.sign({ sub: 'user-3', display_name: 'Otter' }, jwtSecret);
    const socket = makeSocket({ authToken: token });

    expect(runMiddleware(socket)).toBeUndefined();
    expect((socket as AuthenticatedSocket).user).toEqual({
      userId: 'user-3',
      email: '',
      displayName: 'Otter',
      roles: [],
    });

    const bare = makeSocket({ authToken: jwt.sign({ sub: 'user-4' }, jwtSecret) });
    runMiddleware(bare);
    expect((bare as AuthenticatedSocket).user?.displayName).toBe('Anonymous');
  });

  it('rejects a token signed with a different secret', () => {
    const forged = jwt.sign({ sub: 'attacker' }, randomBytes(32).toString('hex'));
    const socket = makeSocket({ authToken: forged });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
    expect((socket as AuthenticatedSocket).user).toBeUndefined();
  });

  it('rejects an expired token', () => {
    const expired = jwt.sign(
      { sub: 'user-1', exp: Math.floor(Date.now() / 1000) - 60 },
      jwtSecret,
    );
    const socket = makeSocket({ authToken: expired });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
    expect((socket as AuthenticatedSocket).user).toBeUndefined();
  });

  it('rejects an unsigned (alg=none) token', () => {
    const encode = (part: object) =>
      Buffer.from(JSON.stringify(part)).toString('base64url');
    const unsigned = `${encode({ alg: 'none', typ: 'JWT' })}.${encode({ sub: 'attacker' })}.`;
    const socket = makeSocket({ authToken: unsigned });

    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
    expect((socket as AuthenticatedSocket).user).toBeUndefined();
  });

  it('rejects a malformed token', () => {
    const socket = makeSocket({ authorization: 'Bearer not-a-jwt' });
    expect(runMiddleware(socket)?.message).toBe('Invalid or expired token');
  });
});

describe('extractUserFromSocket', () => {
  it('returns the authenticated user when present', () => {
    const socket = makeSocket() as AuthenticatedSocket;
    socket.user = { userId: 'u', email: 'e', displayName: 'd', roles: ['ADMIN'] };
    expect(extractUserFromSocket(socket)).toBe(socket.user);
  });

  it('returns an anonymous user keyed by socket id otherwise', () => {
    const socket = makeSocket({ id: 'sock-42' });
    expect(extractUserFromSocket(socket)).toEqual({
      userId: 'anon-sock-42',
      email: '',
      displayName: 'Anonymous',
      roles: [],
    });
  });
});
