# AVO

The foundation of AVO: a FastAPI service with a PostgreSQL 16 database, and a React web client.
There are no patient, claim or appointment screens or APIs yet.

| Path | Content |
|---|---|
| `app/` | The API, its data model and its seed data |
| `migrations/` | Alembic migrations |
| `tests/` | API tests |
| `frontend/` | The web client: one page that shows whether the system is up |
| `docs/adr/` | Decisions: [technology stack](docs/adr/0001-technology-stack.md), [data model and encryption](docs/adr/0002-data-model-and-encryption.md) |

## Run it

You need Docker. Copy `.env.example` to `.env` and fill in the required values. These commands make
the two keys (the first needs `pip install cryptography`):

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # FIELD_ENCRYPTION_KEY
python -c "import secrets; print(secrets.token_hex(32))"                                   # FIELD_LOOKUP_KEY
```

```sh
docker compose up --build
```

The web client is on <http://localhost:8080> and the API on <http://localhost:8000/api/health>. The API
container migrates and seeds the database each time it starts. Doing so again adds nothing, and updates
only the dropdown values whose label or place in `app/seed_data/static_codes.csv` has changed.

The API refuses to start when `DATABASE_URL`, `FIELD_ENCRYPTION_KEY` or `FIELD_LOOKUP_KEY` is missing,
and logs the name of each missing value.

## Check a change

```sh
pip install -r requirements-dev.txt
ruff check . && ruff format --check . && mypy
coverage run -m pytest && coverage report
```

The tests use SQLite. To run them on PostgreSQL too, as CI does, set `TEST_POSTGRES_URL` to a database
whose name ends in `_test`. **Its data is deleted.**

After changing `app/models.py`, add a migration with `alembic revision --autogenerate -m "..."`. A test
fails when the migrations and the models differ.

The web client needs Node.js 22 (22.22.2 or later), 24 (24.15.0 or later), or 26 and later:

```sh
cd frontend
npm install
npm run lint && npm run typecheck && npm run coverage && npm run build
```

`npm run dev` serves it with live reload and passes `/api` on to the API on port 8000.

## Pipeline

`ci.yml` runs on every pull request and on `main`: build, lint, types, tests with at least 80 percent
coverage, dependency scans and a secret scan. After it passes on `main`, `deploy-test.yml` pushes images
tagged with the commit to the GitHub Container Registry, deploys them, and checks that
`/api/health` reports that commit.

### Settings a repository administrator must make

1. **Block merges.** Protect `main` and require the checks `API`, `Web client`, `Images` and `Security`.
   Without this a failed check is shown but does not block a merge.
2. **Add a test host.** It needs Docker with Compose, `curl`, and a user who may run Docker. Until
   `TEST_HOST` is set, the deployment is skipped with a notice. Create the GitHub environment `test` with:
   - variables `TEST_HOST` and `TEST_USER`;
   - secrets `TEST_SSH_KEY`, `TEST_SSH_KNOWN_HOSTS`, `POSTGRES_PASSWORD`, `DATABASE_URL`,
     `FIELD_ENCRYPTION_KEY` and `FIELD_LOOKUP_KEY`.

Keep a copy of `FIELD_ENCRYPTION_KEY` in a safe place: GitHub does not show a secret again, and patient
data cannot be read without it. The test environment serves plain HTTP, so use no real patient data there.

## Known gaps

- The full address type, state, city and language lists are awaited from the AVO product owner. Only the
  address types named in the BRD are seeded.
- The no-charge and rush variants of the cancellation reasons are not seeded, because the BRD does not
  name them.
- `frontend/` has no `package-lock.json` yet, so CI and the image build run `npm install`. Commit one and
  change both to `npm ci`.
- Actions and images are pinned to version tags, not to digests.
