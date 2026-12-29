# AVO

The foundation of AVO: a FastAPI service with a PostgreSQL 16 database, and a React web client.
Users can sign in through the API, which has the first patient and appointment routes. There are no
screens for them yet.

| Path | Content |
|---|---|
| `app/` | The API, its data model and its seed data |
| `migrations/` | Alembic migrations |
| `tests/` | API tests |
| `frontend/` | The web client: one page that shows whether the system is up |
| `docs/adr/` | Decisions: [technology stack](docs/adr/0001-technology-stack.md), [data model and encryption](docs/adr/0002-data-model-and-encryption.md), [access control and audit](docs/adr/0003-access-control.md) |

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

## Users

There is no screen to manage users. Create the first one on the server, with the system running:

```sh
docker compose exec api python -m app create-user --operator "Your Name" \
  --company "AVO Test Company" --email you@example.com --role CSR --manager
```

The command asks for a password of 12 to 128 characters. When its input is not a terminal, it reads one line
of it instead. A password is never an argument and is never logged.

| Command | What it does |
|---|---|
| `create-user --company --email --role CSR` | Adds a CSR |
| `create-user --company --email --role CLIENT --client` | Adds a user of a client |
| `set-access --email` | Changes the access settings named, from the next request |
| `set-password --email` | Replaces the password, ends a lock, and ends the user's sessions |
| `disable-user --email` | Stops the user from signing in, and ends their sessions |
| `enable-user --email` | Lets the user sign in again, and ends a lock. Earlier sessions stay ended |

The access settings are `--manager` (CSR only), `--scheduling`, `--billing` and `--vendor-relations`. Take one
away with `--no-manager` and so on.

Each command also needs `--operator`, the name of the person who runs it: 1 to 50 printable characters. The
command adds an audit entry with that name and with what changed, such as `manager access: on`.

## API

| Route | Who | What |
|---|---|---|
| `GET /api/health` | everyone | Whether the system is up |
| `POST /api/auth/sign-in` | everyone | Takes `email` and `password`, and sets the session cookie |
| `POST /api/auth/sign-out` | signed in | Ends the session |
| `GET /api/auth/me` | signed in | The user and their access settings |
| `GET /api/patient/getPatientDetailsByPatientId?patientId=` | signed in | A patient and their claims |
| `POST /api/patient/restrictVendor` | managers | Takes `patientId`, `vendorId` and `reason` |
| `GET /api/appointment/getAppointmentDetailsById?appointmentId=` | signed in | An appointment |

A user reaches only records of their company, and a client user only those of their client. Every `POST` needs
the content type `application/json`, also when it has no body. An error is
`{"code": "...", "message": "..."}`: 401 without a signed-in user, and 403 for an action or record the user
may not reach, or a record that does not exist. An unexpected failure is a 500 with the code `internal_error`;
its cause is only in the log of the server.

Every new route needs a signed-in user unless its path is added to `PUBLIC_PATHS` in `app/access.py`. Start its
queries in `app/scoping.py`, ask `app/permissions.py` whether the user may act, and add an audit entry with
`app/audit.py` before the commit.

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
npm ci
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
- Actions and images are pinned to version tags, not to digests.
- `create-user` needs a company that exists. Outside production the seeds add `AVO Test Company`; for
  production nothing adds a company yet.
- The gaps in sign-in, such as no limit by IP address, are in
  [ADR 0003](docs/adr/0003-access-control.md#known-gaps).
