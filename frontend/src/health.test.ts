import { expect, test, vi } from 'vitest';

import { fetchHealth } from './health';

function answer(body: string, status = 200) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(body, { status }));
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

test('asks the health endpoint and reports a system that is up', async () => {
  const fetchMock = answer('{"status":"ok","database":"up","version":"abc123"}');
  const { signal } = new AbortController();

  expect(await fetchHealth(signal)).toEqual({ kind: 'up', version: 'abc123' });
  expect(fetchMock).toHaveBeenCalledWith('/api/health', { signal });
});

test('reads the body of a 503 to report a database that is down', async () => {
  answer('{"status":"unavailable","database":"down","version":"abc123"}', 503);

  expect(await fetchHealth(new AbortController().signal)).toEqual({
    kind: 'down',
    version: 'abc123',
  });
});

test.each([
  ['an error page of the proxy', '<html>502 Bad Gateway</html>', 502],
  ['JSON that is not an object', 'null', 200],
  ['an error in JSON', '{"detail":"Internal Server Error"}', 500],
  ['a body without a version', '{"database":"up"}', 200],
])('reports %s as unreachable', async (_name, body, status) => {
  answer(body, status);

  expect(await fetchHealth(new AbortController().signal)).toEqual({ kind: 'unreachable' });
});

test('reports a network failure as unreachable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

  expect(await fetchHealth(new AbortController().signal)).toEqual({ kind: 'unreachable' });
});
