import { loadConfig } from '../config';

describe('loadConfig', () => {
  beforeEach(() => {
    jest.replaceProperty(process, 'env', {
      ...process.env,
      REDIS_HOST: ' redis ',
      JWT_SECRET: ' configured signing key ',
    });
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  describe.each(['REDIS_HOST', 'JWT_SECRET'])('%s', (key) => {
    it('rejects a missing value', () => {
      delete process.env[key];
      expect(loadConfig).toThrow(`${key} must be set`);
    });

    it.each(['', ' \t'])('rejects the blank value %j', (value) => {
      process.env[key] = value;
      expect(loadConfig).toThrow(`${key} must be set`);
    });
  });

  it('trims the Redis host and preserves the configured JWT signing key', () => {
    const config = loadConfig();
    expect(config.redis.host).toBe('redis');
    expect(config.jwt.secret).toBe(process.env.JWT_SECRET);
  });
});
