export type HealthResult =
  | { kind: 'up'; version: string }
  | { kind: 'down'; version: string }
  | { kind: 'unreachable' };

interface HealthBody {
  database: 'up' | 'down';
  version: string;
}

function isHealthBody(body: unknown): body is HealthBody {
  if (typeof body !== 'object' || body === null) return false;
  const { database, version } = body as Record<string, unknown>;
  return (database === 'up' || database === 'down') && typeof version === 'string';
}

/**
 * Ask the API for its health. The API answers 503 with a body when its database is down. Any other
 * answer, such as an error page of the proxy, means that the API itself was not reached.
 */
export async function fetchHealth(signal: AbortSignal): Promise<HealthResult> {
  try {
    const response = await fetch('/api/health', { signal });
    const body: unknown = await response.json();
    if (!isHealthBody(body)) return { kind: 'unreachable' };
    return { kind: body.database, version: body.version };
  } catch {
    return { kind: 'unreachable' };
  }
}
