# ADR 0002: Data model and encryption

- Status: proposed with SDLC-146
- Work item: SDLC-146

## Tables

The tables use the BRD staging names. Every patient, claim and appointment belongs to a company. The
patient, claim and address tables hold the fields of the BRD forms. The appointment tables hold only the
fields of the BRD data table: the other fields of the appointment form belong to the later stories that
build it.

- `tbl_company`, `tbl_client`, `tbl_contact`, `tbl_vendor` and `tbl_rate_sheet` are not in the BRD data
  table. The foreign keys and the seed data need them, so they hold only what that takes. A rate sheet has
  no rates yet.
- A dropdown column stores the `code` of a `tbl_static_code` row. The database does not check it, because
  the code is unique only together with its type. The APIs that write these columns must check it.
- A preferred vendor has a kind. `Interpretation` has no route; `Route` has a pickup and a drop address.
- Rule P2: a partial unique index on the company and `cell_phone_lookup` covers active patients only.
- Rule P3: a claim number is unique in its company.
- Rule A10: a date and time is stored in UTC, and an appointment also stores its timezone name. A value
  without a timezone is refused.
- The database does not check that a claim and its patient belong to the same company. The APIs must.

## Encryption

The application encrypts these columns with Fernet (AES-128 in CBC mode with HMAC-SHA256) and
`FIELD_ENCRYPTION_KEY`. Without the key they are unreadable in a copy of the database.

The length limits are those of the BRD screens. Ciphertext is longer than its value, so the database cannot
enforce them: **the API stories that write these columns must.** Limits of other columns are column lengths.

| Table | Encrypted column | Limit |
|---|---|---|
| `tbl_patient` | `first_name`, `last_name` | 20 |
| `tbl_patient` | `middle_initial` | 5 |
| `tbl_patient` | `email`, `employer` | 45 |
| `tbl_patient` | `landline_extension` | 10 |
| `tbl_patient` | `important_information` | 500 |
| `tbl_patient` | `special_instructions`, `cell_phone`, `landline`, `date_of_birth` | none given |
| `tbl_claim` | `notes` | 500 |
| `tbl_claim` | `special_instructions` | none given |
| `tbl_address` | `phone` | none given |
| `tbl_address` | `phone_extension` | 10 |

The BRD has no patient field called notes: `important_information` and `special_instructions` are the notes
that SDLC-146 asks to encrypt. An extension is part of a phone number, so it is encrypted too.

Equal values have different ciphertext, so SQL cannot search, sort or compare these columns. To enforce
rule P2, `cell_phone_lookup` holds an HMAC-SHA256 of the digits, made with a second key,
`FIELD_LOOKUP_KEY`. The North American country code is left out, so `+1 555 010 0001` and `(555) 010-0001`
are the same number. A bulk SQL update of `cell_phone` does not update the lookup: change it on the model.

### Consequences

- A lost encryption key means lost data. There is no key rotation yet.
- Searching for a patient by name needs a design of its own.

## Open points for the product owner

- Apart from the address phone and its extension, addresses are **not encrypted**. Neither are the injury
  date and the injury description. SDLC-146 does not list them. Confirm this before real patient data is
  stored. The same goes for the other patient columns outside the table above, such as height, weight and
  gender.
- The BRD does not state the unit of distance. The column is `distance_miles`, which is an assumption.
- The BRD gives no length for a city or a state. The columns allow 100 and 64 characters.
