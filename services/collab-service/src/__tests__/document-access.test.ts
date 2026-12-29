import {
  DocumentAccessService,
  deniedStatus,
  documentRoomName,
  isValidDocumentId,
  parseDocumentRoom,
} from '../services/document-access';

const DOC_ID = '6eb77994-9435-451d-84e3-9ad893052542';
const user = { userId: 'user-1', email: '', displayName: 'U', roles: [] };

const mockLogger = {
  info: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
} as never;

describe('document room parsing', () => {
  it('accepts document-<uuid> rooms and normalizes case', () => {
    expect(parseDocumentRoom(`/document-${DOC_ID}`)).toBe(DOC_ID);
    expect(parseDocumentRoom(`/collab/document-${DOC_ID.toUpperCase()}`)).toBe(DOC_ID);
    expect(documentRoomName(DOC_ID.toUpperCase())).toBe(`document-${DOC_ID}`);
  });

  it.each([
    '/',
    '/document-',
    '/document-123',
    `/${DOC_ID}`,
    `/doc-${DOC_ID}`,
    `/document-${DOC_ID}/x`,
  ])('rejects %s', (path) => {
    expect(parseDocumentRoom(path)).toBeNull();
  });

  it('validates document ids', () => {
    expect(isValidDocumentId(DOC_ID)).toBe(true);
    expect(isValidDocumentId('../etc')).toBe(false);
    expect(isValidDocumentId(undefined)).toBe(false);
  });

  it('maps denials to 401/403/503', () => {
    expect(deniedStatus('unauthenticated')).toBe(401);
    expect(deniedStatus('forbidden')).toBe(403);
    expect(deniedStatus('not_found')).toBe(403);
    expect(deniedStatus('invalid')).toBe(403);
    expect(deniedStatus('unavailable')).toBe(503);
  });
});

describe('DocumentAccessService', () => {
  const fetchMock = jest.fn();
  const originalFetch = global.fetch;

  beforeEach(() => {
    fetchMock.mockReset();
    global.fetch = fetchMock as unknown as typeof fetch;
  });

  afterAll(() => {
    global.fetch = originalFetch;
  });

  function service(cacheTtlMs = 0) {
    return new DocumentAccessService(
      { baseUrl: 'http://document-service:8083/', timeoutMs: 1000, cacheTtlMs },
      mockLogger,
    );
  }

  function respond(status: number) {
    fetchMock.mockResolvedValueOnce(new Response(null, { status }));
  }

  it('asks document-service with the caller token and allows on 200', async () => {
    respond(200);
    await expect(service().check(DOC_ID, user, 'tok')).resolves.toBe('allowed');
    expect(fetchMock).toHaveBeenCalledWith(
      `http://document-service:8083/api/v1/documents/${DOC_ID}`,
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer tok',
          'X-User-ID': 'user-1',
        }),
      }),
    );
  });

  it.each([
    [401, 'unauthenticated'],
    [403, 'forbidden'],
    [404, 'not_found'],
    [500, 'unavailable'],
  ])('maps document-service %i to %s', async (status, decision) => {
    respond(status);
    await expect(service().check(DOC_ID, user, 'tok')).resolves.toBe(decision);
  });

  it('fails closed when document-service is unreachable', async () => {
    fetchMock.mockRejectedValueOnce(new Error('ECONNREFUSED'));
    await expect(service().check(DOC_ID, user, 'tok')).resolves.toBe('unavailable');
  });

  it('rejects malformed ids without calling document-service', async () => {
    await expect(service().check('../../admin', user, 'tok')).resolves.toBe('invalid');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('caches only allowed decisions per user', async () => {
    const svc = service(60000);
    respond(200);
    await svc.check(DOC_ID, user, 'tok');
    await expect(svc.check(DOC_ID, user, 'tok')).resolves.toBe('allowed');
    expect(fetchMock).toHaveBeenCalledTimes(1);

    respond(403);
    await expect(svc.check(DOC_ID, { ...user, userId: 'user-2' }, 'tok2')).resolves.toBe(
      'forbidden',
    );
    respond(403);
    await expect(svc.check(DOC_ID, { ...user, userId: 'user-2' }, 'tok2')).resolves.toBe(
      'forbidden',
    );
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
