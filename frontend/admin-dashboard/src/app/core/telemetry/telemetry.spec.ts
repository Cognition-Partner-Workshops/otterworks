import { initTelemetry, parseResourceAttributes, resourceAttributes } from './telemetry';

describe('telemetry config', () => {
  it('parses OTEL_RESOURCE_ATTRIBUTES pairs and skips malformed ones', () => {
    expect(parseResourceAttributes('service.namespace=otterworks, deployment.environment=clickhouse,bad,=x')).toEqual({
      'service.namespace': 'otterworks',
      'deployment.environment': 'clickhouse',
    });
    expect(parseResourceAttributes(undefined)).toEqual({});
  });

  it('defaults service.name to admin-dashboard', () => {
    expect(resourceAttributes({ enabled: true, resource_attributes: 'service.namespace=otterworks' })).toEqual({
      'service.namespace': 'otterworks',
      'service.name': 'admin-dashboard',
    });
    expect(resourceAttributes({ enabled: true, service_name: 'custom' })['service.name']).toBe('custom');
  });

  it('stays off when the config says disabled or cannot be read', async () => {
    const disabled = (() => Promise.resolve(new Response('{"enabled":false}'))) as typeof fetch;
    const missing = (() => Promise.resolve(new Response('nope', { status: 404 }))) as typeof fetch;
    const broken = (() => Promise.reject(new Error('offline'))) as typeof fetch;
    expect(await initTelemetry(disabled)).toBeFalse();
    expect(await initTelemetry(missing)).toBeFalse();
    expect(await initTelemetry(broken)).toBeFalse();
  });
});
