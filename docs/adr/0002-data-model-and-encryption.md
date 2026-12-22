# ADR 0002: Data model and encryption

- Status: proposed with SDLC-146
- Work item: SDLC-146

## Tables

The tables use the BRD staging names. Every patient, claim and appointment belongs to a company.

- `tbl_company`, `tbl_client`, `tbl_contact`, `tbl_vendor` and `tbl_rate_sheet` are not in the BRD data
  table. The foreign keys and the seed data need them, so they hold only what that takes. A rate sheet has
  no rates yet.
- A dropdown column stores the `code` of a `tbl_static_code` row. The database does not check it, because
  the code is unique only together with its type. The APIs that write these columns must check it.
- Rule P2: a partial unique index on the company and `cell_phone_lookup` covers active patients only.
- Rule P3: a claim number is unique in its company.
- Rule A10: a date and time is stored in UTC, and an appointment also stores its timezone name. A value
  without a timezone is refused.
- The database does not check that a claim and its patient belong to the same company. The APIs must.

## Encryption

The first name, middle initial, last name, email, cell phone, landline, date of birth, employer and notes
of a patient, and the notes of a claim, are encrypted by the application with Fernet (AES-128 in CBC mode
with HMAC-SHA256) and `FIELD_ENCRYPTION_KEY`. A copy of the database is unreadable without the key.

Equal values have different ciphertext, so SQL cannot search, sort or compare these columns. To enforce
rule P2, `cell_phone_lookup` holds an HMAC-SHA256 of the digits, made with a second key,
`FIELD_LOOKUP_KEY`. The North American country code is left out, so `+1 555 010 0001` and `(555) 010-0001`
are the same number. A bulk SQL update of `cell_phone` does not update the lookup: change it on the model.

### Consequences

- A lost encryption key means lost data. There is no key rotation yet.
- Searching for a patient by name needs a design of its own.
- Addresses, the injury date and the injury description are not in the list of SDLC-146 and are **not
  encrypted**. The product owner should confirm this before real patient data is stored.

## To confirm against the BRD

This work was done from SDLC-146 and its plan, without the BRD document itself. Where they give no detail,
the following were chosen here:

- the parts of an address: two lines, city, state and postal code;
- which columns are required, and all column lengths except the 30 characters of a claim number;
- distance in miles;
- patient preferences are the languages and the preferred and restricted vendors. Any other preference on
  the BRD form is missing.
