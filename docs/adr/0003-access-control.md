# ADR 0003: Access control and audit

- Status: proposed with SDLC-150
- Work item: SDLC-150

**The AVO product owner still has to confirm the sign-in method.** The story names them as the owner of that
decision. Email and password was chosen by the developer so that the work could start.

## Sign-in

- Users sign in with an email and a password that AVO keeps. An email is unique, and is stored trimmed and
  in lower case.
- A password has 12 to 128 characters. It is hashed with scrypt from the Python standard library (n=2^15,
  r=8, p=3) and a random salt. The parameters are stored with the hash, so they can be raised later.
- Five wrong passwords in a row lock the user for 15 minutes. The database adds to the count, so attempts at
  the same time all count. Attempts during a lock do not make it longer.
- An unknown email, a wrong password, and a locked or disabled user all get the same 401. An unknown email
  takes the same hashing work.

## Sessions

- The browser holds a random token of 32 bytes in the cookie `avo_session`: `HttpOnly`, `SameSite=Strict`,
  `Path=/api`, and `Secure` when `APP_ENV` is `production`. The test environment serves plain HTTP, where a
  secure cookie would not be sent.
- The database holds only the SHA-256 of the token.
- A session ends after 30 minutes without a request, after 12 hours, at sign-out, and when the user gets a
  new password, is disabled or is enabled again. Sign-in deletes the sessions that have ended.
- A request that changes something must have the content type `application/json`. A form on another site
  cannot send that.

## Identity and permissions

- One check runs before every route. Only the paths in `PUBLIC_PATHS` of `app/access.py` need no user, so a
  new route is protected without doing anything. It also runs before the body is read, so a request without a
  user gets 401 whatever its body is.
- The role, the settings, the company and the client are read from the database on each request. A change
  counts from the next one.
- `app/permissions.py` holds the action table of the BRD. Manager access is a setting of a CSR, not a role.
  The scheduling, billing and vendor relations settings can also be given to a client user, because the BRD
  lets such a client user cancel within 24 hours.
- The table does not mention approving a client's draft. Every CSR may, and no client user.
- The caller says whether an appointment is within 24 hours. How weekends count (rule A6) belongs to the
  story about cancelling.

## Records a user reaches

- `app/scoping.py` limits every query to the user's company and, for a client user, to the records with a
  claim of their client. Of a patient with claims of two clients, each client sees only its own.
- A record that is out of reach and one that does not exist get the same 403, so ids cannot be probed.
- The database checks that the client of a user belongs to the company of the user.

## Audit

- `tbl_audit_entry` holds the company, the user, the action (create, change, cancel or approve), the type and
  id of the record, and the time in UTC. It holds no patient data.
- An entry is part of the transaction of its change: both are saved, or neither is.
- For a server command there is no signed-in user. The actor is `command line: ` and the name given with
  `--operator`, which every user command requires. **The name is what the operator typed, not proof of who they
  are.** Who can run a command is decided by who can reach the server.
- The entry of a user command says in `detail` what the command set: the role and the settings that are on for
  a new user, each setting named by `set-access`, or `password`, `disabled` or `enabled`. It holds names and
  settings only, never a password, an email or patient data.
- Triggers in the database refuse to change or delete an entry, whether through the application or not, one at a
  time or in bulk. On PostgreSQL they also refuse `TRUNCATE`. They are in migration 0002, because Alembic does
  not generate or compare triggers.
- The triggers do not stop the owner of the table or a database administrator, who can remove them. AVO uses one
  database user for the migrations and the API, so that user is the owner.

## Known gaps

- Sign-in has no limit by IP address. Someone can try one password for many users, keep a user locked, or use
  up memory: each attempt takes 32 MiB while it is hashed. Add a limit before AVO is open to the internet.
- There is no password reset by email, no multi-factor sign-in and no single sign-on.
- Sign-ins are not audited.
- The BRD gives no limit for the reason of a restriction. The API allows 500 characters.
