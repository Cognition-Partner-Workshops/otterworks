import express from 'express';
import { createServer, type Server } from 'http';
import jwt from 'jsonwebtoken';
import { createPresenceRouter } from '../handlers/presence-routes';
import { authorizeYjsUpgrade } from '../handlers/yjs-upgrade';
import { PresenceHandler } from '../handlers/presence';
import { AwarenessService } from '../services/awareness';
import { verifyAccessToken, isAdmin } from '../middleware/auth';
import type { AccessDecision, DocumentAccessChecker } from '../services/document-access';

const JWT_SECRET = 'test-secret-key-for-unit-tests';
const OWNED_DOC = '6eb77994-9435-451d-84e3-9ad893052542';
const OTHER_DOC = '0b7c2f4e-1d2a-4b8e-9c3f-5a6d7e8f9a0b';

const mockLogger = {
  info: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
} as never;

function token(payload: Record<string, unknown>): string {
  return jwt.sign(payload, JWT_SECRET, { expiresIn: '1h' }); // nosemgrep: javascript.jsonwebtoken.security.jwt-hardcode.hardcoded-jwt-secret
}

const ownerToken = token({ sub: 'owner', name: 'Owner', roles: ['USER'] });
const otherToken = token({ sub: 'other', name: 'Other', roles: ['USER'] });
const adminToken = token({ sub: 'admin', name: 'Admin', roles: ['ADMIN'] });

// Only "owner" may open OWNED_DOC; every other document does not exist.
const documentAccess: DocumentAccessChecker = {
  check: jest.fn(async (documentId: string, user): Promise<AccessDecision> => {
    if (documentId === OWNED_DOC)
      return user.userId === 'owner' ? 'allowed' : 'forbidden';
    return documentId === OTHER_DOC ? 'not_found' : 'invalid';
  }),
};

interface PresenceBody {
  count?: number;
  users?: unknown;
  documents?: unknown;
}

describe('verifyAccessToken', () => {
  it('returns the user from a valid access token', () => {
    expect(verifyAccessToken(adminToken, JWT_SECRET)).toMatchObject({
      userId: 'admin',
      roles: ['ADMIN'],
    });
    expect(isAdmin(verifyAccessToken(adminToken, JWT_SECRET))).toBe(true);
    expect(isAdmin(verifyAccessToken(ownerToken, JWT_SECRET))).toBe(false);
  });

  it('rejects refresh tokens, tokens without subject and bad signatures', () => {
    expect(() =>
      verifyAccessToken(token({ sub: 'x', type: 'refresh' }), JWT_SECRET),
    ).toThrow();
    expect(() => verifyAccessToken(token({ name: 'x' }), JWT_SECRET)).toThrow();
    expect(() => verifyAccessToken(ownerToken, 'wrong-secret')).toThrow();
  });
});

describe('presence routes', () => {
  let server: Server;
  let baseUrl: string;

  beforeAll((done) => {
    const awareness = new AwarenessService(mockLogger);
    awareness.addUser(OWNED_DOC, 'sock-1', 'owner', 'Owner', 'owner@example.com');
    const app = express();
    app.use(
      '/api/v1/collab',
      createPresenceRouter({
        presenceHandler: new PresenceHandler(awareness, mockLogger),
        documentAccess,
        jwtSecret: JWT_SECRET,
        logger: mockLogger,
      }),
    );
    server = createServer(app).listen(0, () => {
      const addr = server.address();
      baseUrl = `http://127.0.0.1:${typeof addr === 'object' && addr ? addr.port : 0}`;
      done();
    });
  });

  afterAll((done) => {
    server.close(done);
  });

  async function get(path: string, bearer?: string) {
    const res = await fetch(`${baseUrl}${path}`, {
      headers: bearer ? { Authorization: `Bearer ${bearer}` } : {},
    });
    return { status: res.status, body: (await res.json()) as PresenceBody };
  }

  it('requires authentication', async () => {
    expect((await get(`/api/v1/collab/documents/${OWNED_DOC}/presence`)).status).toBe(
      401,
    );
    expect((await get('/api/v1/collab/documents')).status).toBe(401);
    expect((await get('/api/v1/collab/documents', 'not-a-jwt')).status).toBe(401);
  });

  it('returns presence to a user who can open the document', async () => {
    const res = await get(`/api/v1/collab/documents/${OWNED_DOC}/presence`, ownerToken);
    expect(res.status).toBe(200);
    expect(res.body.count).toBe(1);
  });

  it('denies presence for unauthorized, nonexistent and malformed documents', async () => {
    for (const id of [OWNED_DOC, OTHER_DOC, 'not-a-uuid']) {
      const res = await get(`/api/v1/collab/documents/${id}/presence`, otherToken);
      expect(res.status).toBe(403);
      expect(res.body.users).toBeUndefined();
    }
  });

  it('hides rooms the caller cannot open from the active-document listing', async () => {
    const res = await get('/api/v1/collab/documents', otherToken);
    expect(res.status).toBe(200);
    expect(res.body).toEqual({ documents: [], count: 0 });

    const owner = await get('/api/v1/collab/documents', ownerToken);
    expect(owner.body.documents).toEqual([{ documentId: OWNED_DOC, userCount: 1 }]);
  });

  it('rate-limits each user', async () => {
    const app = express();
    app.use(
      '/api/v1/collab',
      createPresenceRouter({
        presenceHandler: new PresenceHandler(
          new AwarenessService(mockLogger),
          mockLogger,
        ),
        documentAccess,
        jwtSecret: JWT_SECRET,
        logger: mockLogger,
        rateLimit: { windowMs: 60_000, limit: 2 },
      }),
    );
    const limited = createServer(app).listen(0);
    await new Promise((r) => limited.once('listening', r));
    const addr = limited.address();
    const url = `http://127.0.0.1:${typeof addr === 'object' && addr ? addr.port : 0}/api/v1/collab/documents`;
    const call = (bearer: string) =>
      fetch(url, { headers: { Authorization: `Bearer ${bearer}` } }).then(
        (r) => r.status,
      );
    try {
      expect([
        await call(otherToken),
        await call(otherToken),
        await call(otherToken),
      ]).toEqual([200, 200, 429]);
      expect(await call(ownerToken)).toBe(200);
    } finally {
      await new Promise((r) => limited.close(r));
    }
  });

  it('shows every active room to admins', async () => {
    const res = await get('/api/v1/collab/documents', adminToken);
    expect(res.body.documents).toEqual([{ documentId: OWNED_DOC, userCount: 1 }]);
  });
});

describe('authorizeYjsUpgrade', () => {
  const authorize = (url: string, headers = {}) =>
    authorizeYjsUpgrade(url, headers, JWT_SECRET, documentAccess);

  it('authorizes the owner and binds the verified user to the room', async () => {
    await expect(
      authorize(`/document-${OWNED_DOC}?token=${ownerToken}`),
    ).resolves.toEqual({
      ok: true,
      user: expect.objectContaining({ userId: 'owner' }),
      documentRoom: `document-${OWNED_DOC}`,
    });
    await expect(
      authorize(`/document-${OWNED_DOC}`, { authorization: `Bearer ${ownerToken}` }),
    ).resolves.toMatchObject({ ok: true });
  });

  it('rejects missing and invalid tokens with 401', async () => {
    await expect(authorize(`/document-${OWNED_DOC}`)).resolves.toMatchObject({
      ok: false,
      status: 401,
    });
    await expect(authorize(`/document-${OWNED_DOC}?token=bogus`)).resolves.toMatchObject({
      ok: false,
      status: 401,
    });
  });

  it.each([
    ['another user', `/document-${OWNED_DOC}`],
    ['a nonexistent document', `/document-${OTHER_DOC}`],
    ['a malformed room', '/document-abc'],
    ['a room without the document prefix', `/${OWNED_DOC}`],
    ['no room', '/'],
  ])('rejects %s with 403', async (_label, path) => {
    await expect(authorize(`${path}?token=${otherToken}`)).resolves.toMatchObject({
      ok: false,
      status: 403,
    });
  });
});
