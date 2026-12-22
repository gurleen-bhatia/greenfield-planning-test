import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';

import { App } from './App';

afterEach(() => {
  vi.useRealTimers();
});

function healthResponse(database: 'up' | 'down') {
  const status = database === 'up' ? 200 : 503;
  return new Response(JSON.stringify({ database, version: 'abc123' }), { status });
}

/** A request without an answer: it ends only when it is aborted. */
function pendingRequest(_url: string, { signal }: { signal: AbortSignal }) {
  return new Promise<Response>((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(new Error('aborted')));
  });
}

test('says that it is checking, then that the system is up, with the version', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(healthResponse('up')));
  render(<App />);

  expect(screen.getByRole('heading', { name: 'AVO system status' })).toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('Checking the system');
  expect(await screen.findByText('The system is up.')).toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('Version: abc123');
});

test('says that the database is down', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(healthResponse('down')));
  render(<App />);

  expect(await screen.findByText(/The database is down/)).toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('Version: abc123');
});

test('says that the API cannot be reached, and checks again on request', async () => {
  const fetchMock = vi
    .fn()
    .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    .mockResolvedValueOnce(healthResponse('up'));
  vi.stubGlobal('fetch', fetchMock);
  render(<App />);

  expect(await screen.findByText('The API cannot be reached.')).toBeInTheDocument();
  expect(screen.queryByText(/Version/)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Check again' }));

  expect(screen.getByRole('status')).toHaveTextContent('Checking the system');
  expect(await screen.findByText('The system is up.')).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test('gives up on an API that does not answer in ten seconds', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn(pendingRequest));
  render(<App />);

  await act(() => vi.advanceTimersByTimeAsync(9_999));
  expect(screen.getByRole('status')).toHaveTextContent('Checking the system');

  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(screen.getByRole('status')).toHaveTextContent('The API cannot be reached.');
});

test('ignores the answer to a check that was replaced by a new one', async () => {
  const fetchMock = vi
    .fn()
    .mockImplementationOnce(pendingRequest)
    .mockResolvedValueOnce(healthResponse('up'));
  vi.stubGlobal('fetch', fetchMock);
  render(<App />);

  fireEvent.click(screen.getByRole('button', { name: 'Check again' }));

  expect(await screen.findByText('The system is up.')).toBeInTheDocument();
  expect(screen.queryByText('The API cannot be reached.')).not.toBeInTheDocument();
});
