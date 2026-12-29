# ADR 0001: Technology stack

- Status: accepted by the developer on 2026-12-23, before the work on SDLC-146 started
- Work item: SDLC-146

## Decision

| Concern | Choice |
|---|---|
| API | FastAPI on Python 3.12, SQLAlchemy 2 and Alembic |
| Database | PostgreSQL 16 |
| Web client | React and TypeScript, built with Vite |
| Test environment | Docker Compose. The host is added later |
| Secret store | Secrets of the GitHub environment `test`, passed to the application at deployment |
| Pipeline | GitHub Actions and the GitHub Container Registry |

The API is at the root of the repository, because the platform verifies the project it finds there. The
web client is in `frontend/`, and GitHub Actions verifies it.

## Consequences

- The deployment is skipped, with a notice, until a host is set. Until then the deployment part of AC-1
  is not proven.
- GitHub can block a merge only when `main` is protected and requires the CI checks (AC-2). That is a
  repository setting, not a file.
- The secrets are not in a file on the host, but Docker keeps the environment of a running container, so
  anyone who may run Docker on the host can read them.
- Tests run on SQLite for speed and on PostgreSQL in CI. Columns use only types that both support.
