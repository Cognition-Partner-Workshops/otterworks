/**
 * Browser OpenTelemetry bootstrap. /config/otel.json (rendered by nginx) says whether the
 * tenant collector is wired; only then is the SDK chunk loaded and started.
 */
export interface TelemetryConfig {
  enabled: boolean;
  service_name?: string;
  resource_attributes?: string;
}

export const TELEMETRY_CONFIG_URL = '/config/otel.json';
export const DEFAULT_SERVICE_NAME = 'admin-dashboard';

/** Parses OTEL_RESOURCE_ATTRIBUTES syntax: `key1=value1,key2=value2`. */
export function parseResourceAttributes(raw: string | undefined): Record<string, string> {
  const attributes: Record<string, string> = {};
  for (const pair of (raw ?? '').split(',')) {
    const separator = pair.indexOf('=');
    if (separator <= 0) {
      continue;
    }
    const key = pair.slice(0, separator).trim();
    if (key) {
      attributes[key] = decodeURIComponent(pair.slice(separator + 1).trim());
    }
  }
  return attributes;
}

export function resourceAttributes(config: TelemetryConfig): Record<string, string> {
  return {
    ...parseResourceAttributes(config.resource_attributes),
    'service.name': config.service_name || DEFAULT_SERVICE_NAME,
  };
}

export async function initTelemetry(fetchFn: typeof fetch = fetch.bind(window)): Promise<boolean> {
  try {
    const response = await fetchFn(TELEMETRY_CONFIG_URL, { cache: 'no-store' });
    if (!response.ok) {
      return false;
    }
    const config = (await response.json()) as TelemetryConfig;
    if (!config.enabled) {
      return false;
    }
    const { startTelemetry } = await import('./telemetry-sdk');
    startTelemetry(resourceAttributes(config));
    return true;
  } catch {
    // Telemetry is optional: never block or break the app.
    return false;
  }
}
