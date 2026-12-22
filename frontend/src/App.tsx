import { useEffect, useState } from 'react';

import { fetchHealth, type HealthResult } from './health';

const TIMEOUT_MS = 10_000;

type State = HealthResult | { kind: 'checking' };

const MESSAGES: Record<State['kind'], string> = {
  checking: 'Checking the system…',
  up: 'The system is up.',
  down: 'The database is down. The API is running but cannot reach it.',
  unreachable: 'The API cannot be reached.',
};

export function App() {
  const [state, setState] = useState<State>({ kind: 'checking' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    void fetchHealth(controller.signal).then((result) => {
      clearTimeout(timer);
      if (current) setState(result);
    });
    return () => {
      current = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [attempt]);

  function checkAgain() {
    setState({ kind: 'checking' });
    setAttempt((previous) => previous + 1);
  }

  return (
    <main>
      <h1>AVO system status</h1>
      <div role="status" className={`status status-${state.kind}`}>
        <p>{MESSAGES[state.kind]}</p>
        {'version' in state && <p>Version: {state.version}</p>}
      </div>
      <button type="button" onClick={checkAgain}>
        Check again
      </button>
    </main>
  );
}
