import { act, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';

test('shows the page in the root element', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
  document.body.innerHTML = '<div id="root"></div>';

  await act(async () => {
    await import('./main');
  });

  expect(await screen.findByText('The API cannot be reached.')).toBeInTheDocument();
});
