"""Who reaches which route and record: the acceptance criteria of SDLC-150."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.routing import Route

from app.access import PUBLIC_PATHS, SESSION_COOKIE
from app.audit import record_audit
from app.models import (
    Appointment,
    AuditEntry,
    Claim,
    PatientRestrictedVendor,
    User,
    UserSession,
)
from tests.world import World, open_session

ClientOf = Callable[[int], TestClient]

PATIENT = "/api/patient/getPatientDetailsByPatientId"
APPOINTMENT = "/api/appointment/getAppointmentDetailsById"
RESTRICT = "/api/patient/restrictVendor"

NOT_SIGNED_IN = {"code": "not_signed_in", "message": "Sign in to continue."}
NO_ACCESS = {"code": "no_access", "message": "You do not have access to this record or action."}
INVALID = {
    "code": "invalid_request",
    "message": "The request has a missing, unknown or invalid value.",
}


def get_patient(client: TestClient, patient_id: int) -> Response:
    response: Response = client.get(PATIENT, params={"patientId": patient_id})
    return response


def get_appointment(client: TestClient, appointment_id: int) -> Response:
    response: Response = client.get(APPOINTMENT, params={"appointmentId": appointment_id})
    return response


def restrict(client: TestClient, world: World, **changes: Any) -> Response:
    body: dict[str, Any] = {
        "patientId": world.own.patient_id,
        "vendorId": world.vendor_id,
        "reason": "Was late twice",
    }
    response: Response = client.post(RESTRICT, json={**body, **changes})
    return response


def routes_of(api: FastAPI) -> list[tuple[str, str]]:
    """The method and path of every route. A kind of route this does not know fails the test."""
    found: list[tuple[str, str]] = []
    for route in api.routes:
        assert isinstance(route, Route), f"{route} is not covered by the access check"
        found += [(method, route.path) for method in sorted(route.methods or ())]
    assert set(api.openapi()["paths"]) <= {path for _, path in found}
    return found


# AC-1: a manager-only action, and its audit entry.


def test_a_manager_restricts_a_vendor_and_it_is_audited(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    before = datetime.now(UTC)

    response = restrict(client_of(world.manager_id), world, reason="  Was late twice ")

    assert response.status_code == 201
    assert response.json() == {
        "patientId": world.own.patient_id,
        "vendorId": world.vendor_id,
    }
    stored = session.scalars(select(PatientRestrictedVendor)).one()
    assert (stored.patient_id, stored.vendor_id) == (world.own.patient_id, world.vendor_id)
    assert stored.reason == "Was late twice"
    entry = session.scalars(select(AuditEntry)).one()
    assert entry.company_id == world.company_id
    assert entry.actor_user_id == world.manager_id
    assert entry.actor_text is None
    assert entry.action == "create"
    assert entry.record_type == "patient_restricted_vendor"
    assert entry.record_id == f"{world.own.patient_id}:{world.vendor_id}"
    assert before <= entry.occurred_at <= datetime.now(UTC)
    assert entry.occurred_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize("user", ["csr_id", "client_user_id"])
def test_without_manager_access_a_vendor_is_not_restricted_or_audited(
    client_of: ClientOf,
    session: Session,
    world: World,
    user: str,
) -> None:
    response = restrict(client_of(getattr(world, user)), world)

    assert response.status_code == 403
    assert response.json() == NO_ACCESS
    assert session.scalars(select(PatientRestrictedVendor)).all() == []
    assert session.scalars(select(AuditEntry)).all() == []


def test_a_vendor_is_restricted_only_once_for_a_patient(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    client = client_of(world.manager_id)
    assert restrict(client, world).status_code == 201

    response = restrict(client, world, reason="Another reason")

    assert response.status_code == 409
    assert response.json()["code"] == "already_restricted"
    assert session.scalars(select(PatientRestrictedVendor)).one().reason == "Was late twice"
    assert len(session.scalars(select(AuditEntry)).all()) == 1


def test_a_manager_reaches_only_patients_and_vendors_of_the_company(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    client = client_of(world.manager_id)

    for changes in (
        {"vendorId": world.other_company_vendor_id},
        {"vendorId": 999_999},
        {"patientId": world.other_company.patient_id},
        {"patientId": 999_999},
    ):
        response = restrict(client, world, **changes)
        assert response.status_code == 403
        assert response.json() == NO_ACCESS
    assert session.scalars(select(PatientRestrictedVendor)).all() == []
    assert session.scalars(select(AuditEntry)).all() == []


def test_a_change_is_not_saved_without_its_audit_entry(
    api: FastAPI,
    session: Session,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def record_unusable_entry(session: Session, **values: Any) -> None:
        # The database refuses an entry without a record type.
        record_audit(session, **{**values, "record_type": None})

    monkeypatch.setattr("app.patient_api.record_audit", record_unusable_entry)
    client = TestClient(api, raise_server_exceptions=False)
    client.cookies.set(SESSION_COOKIE, open_session(session, world.manager_id))

    assert restrict(client, world).status_code == 500

    assert session.scalars(select(PatientRestrictedVendor)).all() == []
    assert session.scalars(select(AuditEntry)).all() == []


# AC-2: records of another client or company.


@pytest.mark.parametrize("records", ["other_client", "other_company"])
def test_a_client_user_gets_no_record_of_others(
    client_of: ClientOf,
    world: World,
    records: str,
) -> None:
    client = client_of(world.client_user_id)
    others = getattr(world, records)

    for response in (
        get_patient(client, others.patient_id),
        get_appointment(client, others.appointment_id),
    ):
        assert response.status_code == 403
        assert response.json() == NO_ACCESS


def test_a_record_that_does_not_exist_gives_the_same_answer(
    client_of: ClientOf,
    world: World,
) -> None:
    client = client_of(world.client_user_id)

    for missing, hidden in (
        (get_patient(client, 999_999), get_patient(client, world.other_client.patient_id)),
        (
            get_appointment(client, 999_999),
            get_appointment(client, world.other_client.appointment_id),
        ),
    ):
        assert missing.status_code == hidden.status_code == 403
        assert missing.content == hidden.content
        assert missing.headers == hidden.headers


def test_a_client_user_reads_the_records_of_their_client(
    client_of: ClientOf,
    world: World,
) -> None:
    client = client_of(world.client_user_id)

    patient = get_patient(client, world.own.patient_id)
    appointment = get_appointment(client, world.own.appointment_id)

    assert patient.status_code == 200
    assert patient.headers["cache-control"] == "no-store"
    assert patient.json() == {
        "id": world.own.patient_id,
        "firstName": "First",
        "middleInitial": None,
        "lastName": "Last",
        "preferredLanguage": "English",
        "qaStatus": "Not Done",
        "claims": [
            {
                "id": world.own.claim_id,
                "claimNumber": "C-1",
                "status": "Open",
                "clientId": world.own.client_id,
            },
        ],
    }
    assert appointment.status_code == 200
    assert appointment.headers["cache-control"] == "no-store"
    body = appointment.json()
    scheduled_at = datetime.fromisoformat(body.pop("scheduledAt"))
    assert scheduled_at == datetime(2027, 1, 4, 14, 30, tzinfo=UTC)
    assert scheduled_at.utcoffset() == timedelta(0)
    assert body == {
        "id": world.own.appointment_id,
        "fileNumber": "F-1",
        "patientId": world.own.patient_id,
        "claimId": world.own.claim_id,
        "timezone": "America/New_York",
        "transportStatus": None,
        "interpretationStatus": None,
        "subStatus": None,
        "draftStatus": None,
    }


def test_a_client_user_sees_only_their_claims_of_a_shared_patient(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    session.execute(
        update(Claim)
        .where(Claim.id == world.other_client.claim_id)
        .values(patient_id=world.own.patient_id),
    )
    session.commit()

    def claims_seen_by(user_id: int) -> list[int]:
        body = get_patient(client_of(user_id), world.own.patient_id).json()
        return [claim["id"] for claim in body["claims"]]

    assert claims_seen_by(world.client_user_id) == [world.own.claim_id]
    assert claims_seen_by(world.csr_id) == [world.own.claim_id, world.other_client.claim_id]


def test_a_shared_patient_does_not_open_the_appointments_of_the_other_client(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    session.execute(
        update(Claim)
        .where(Claim.id == world.other_client.claim_id)
        .values(patient_id=world.own.patient_id),
    )
    session.execute(
        update(Appointment)
        .where(Appointment.id == world.other_client.appointment_id)
        .values(patient_id=world.own.patient_id),
    )
    session.commit()
    client = client_of(world.client_user_id)

    response = get_appointment(client, world.other_client.appointment_id)

    assert response.status_code == 403
    assert response.json() == NO_ACCESS
    assert get_appointment(client, world.own.appointment_id).status_code == 200


def test_a_changed_client_counts_from_the_next_request(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    client = client_of(world.client_user_id)
    assert get_patient(client, world.own.patient_id).status_code == 200

    session.execute(
        update(User)
        .where(User.id == world.client_user_id)
        .values(client_id=world.other_client.client_id),
    )
    session.commit()

    for records, expected in ((world.own, 403), (world.other_client, 200)):
        assert get_patient(client, records.patient_id).status_code == expected
        assert get_appointment(client, records.appointment_id).status_code == expected


def test_a_csr_reads_every_client_of_the_company_but_no_other_company(
    client_of: ClientOf,
    world: World,
) -> None:
    client = client_of(world.csr_id)

    for records, expected in (
        (world.own, 200),
        (world.other_client, 200),
        (world.other_company, 403),
    ):
        assert get_patient(client, records.patient_id).status_code == expected
        assert get_appointment(client, records.appointment_id).status_code == expected


# AC-3: a setting removed during a session.


def test_removed_manager_access_counts_from_the_next_request(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    client = client_of(world.manager_id)
    assert restrict(client, world).status_code == 201

    session.execute(
        update(User).where(User.id == world.manager_id).values(has_manager_access=False),
    )
    session.commit()
    response = restrict(client, world, patientId=world.other_client.patient_id)

    assert response.status_code == 403
    assert response.json() == NO_ACCESS
    # The session itself is still open.
    assert client.get("/api/auth/me").json()["hasManagerAccess"] is False
    assert len(session.scalars(select(PatientRestrictedVendor)).all()) == 1
    assert len(session.scalars(select(AuditEntry)).all()) == 1


def test_a_disabled_user_has_no_identity(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    client = client_of(world.csr_id)
    assert client.get("/api/auth/me").status_code == 200

    session.execute(update(User).where(User.id == world.csr_id).values(is_active=False))
    session.commit()

    assert client.get("/api/auth/me").status_code == 401


# AC-4: requests without a user identity.


@pytest.mark.parametrize("identity", ["none", "unknown", "idle", "too old"])
def test_every_patient_and_appointment_route_needs_an_identity(
    api: FastAPI,
    session: Session,
    world: World,
    identity: str,
) -> None:
    client = TestClient(api)
    token = open_session(session, world.manager_id)
    if identity != "none":
        client.cookies.set(SESSION_COOKIE, "unknown" if identity == "unknown" else token)
    ended = datetime.now(UTC) - timedelta(seconds=1)
    if identity == "idle":
        idle_since = ended - timedelta(minutes=30)
        session.execute(update(UserSession).values(last_seen_at=idle_since))
    if identity == "too old":
        session.execute(update(UserSession).values(expires_at=ended))
    session.commit()
    checked = [
        (method, path)
        for method, path in routes_of(api)
        if path.startswith(("/api/patient/", "/api/appointment/"))
    ]

    assert {path for _, path in checked} == {PATIENT, APPOINTMENT, RESTRICT}
    for method, path in checked:
        response = client.request(method, path)
        assert response.status_code == 401
        assert response.json() == NOT_SIGNED_IN
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "method",
    ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE", "TRACE", "PROPFIND"],
)
def test_no_method_or_spelling_of_a_path_avoids_the_identity_check(
    api: FastAPI,
    world: World,
    method: str,
) -> None:
    client = TestClient(api)
    ids = {"patientId": world.own.patient_id, "appointmentId": world.own.appointment_id}

    for path in (PATIENT, APPOINTMENT, RESTRICT):
        for spelling in (
            path,
            f"{path}/",
            f"/{path}",
            path.replace("/api/", "/api//"),
            path.upper(),
        ):
            # With the host, because a path that starts with two slashes would be read as a host.
            response = client.request(method, f"http://testserver{spelling}", params=ids)
            assert response.status_code == 401, spelling


def test_every_route_needs_an_identity_unless_it_is_public(api: FastAPI) -> None:
    @api.get("/api/new")
    def new_route_without_any_check() -> str:
        return "reached"

    client = TestClient(api)
    routes = routes_of(api)

    assert ("GET", "/api/new") in routes
    assert {path for _, path in routes} >= PUBLIC_PATHS
    for method, path in routes:
        if path not in PUBLIC_PATHS:
            assert client.request(method, path).status_code == 401, f"{method} {path}"


def test_the_public_paths_are_the_agreed_ones() -> None:
    """Written out here, so that making a route public takes a change of this test."""
    agreed = {
        "/api/health",
        "/api/auth/sign-in",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    }

    assert agreed == PUBLIC_PATHS


def test_a_host_header_cannot_make_a_path_public(api: FastAPI) -> None:
    response = TestClient(api).get(PATIENT, headers={"host": "testserver/api/health?"})

    assert response.status_code == 401
    assert response.json() == NOT_SIGNED_IN


@pytest.mark.parametrize(
    ("content", "content_type"),
    [
        ("{", "application/json"),
        ("{}", "application/json"),
        ("patientId=1", "application/x-www-form-urlencoded"),
        ("", "text/plain"),
    ],
)
def test_without_identity_the_answer_is_401_whatever_the_body_is(
    api: FastAPI,
    content: str,
    content_type: str,
) -> None:
    response = TestClient(api).post(
        RESTRICT,
        content=content,
        headers={"content-type": content_type},
    )

    assert response.status_code == 401
    assert response.json() == NOT_SIGNED_IN


# The shape of the other errors.


@pytest.mark.parametrize(
    "changes",
    [
        {"reason": ""},
        {"reason": "   "},
        {"reason": "x" * 501},
        {"reason": "submitted\x00text"},
        {"patientId": 0},
        {"vendorId": 2**31},
        {"submitted": "submitted"},
    ],
)
def test_an_invalid_restriction_is_refused_without_repeating_it(
    client_of: ClientOf,
    session: Session,
    world: World,
    changes: dict[str, Any],
) -> None:
    response = restrict(client_of(world.manager_id), world, **changes)

    assert response.status_code == 422
    assert response.json() == INVALID
    assert session.scalars(select(PatientRestrictedVendor)).all() == []


def test_a_reason_with_half_a_character_is_refused(
    client_of: ClientOf,
    session: Session,
    world: World,
) -> None:
    """JSON can hold one half of a surrogate pair, which no database can store."""
    body = {
        "patientId": world.own.patient_id,
        "vendorId": world.vendor_id,
        "reason": "\ud800",
    }

    response = client_of(world.manager_id).post(
        RESTRICT,
        content=json.dumps(body),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json() == INVALID
    assert session.scalars(select(PatientRestrictedVendor)).all() == []


@pytest.mark.parametrize("patient_id", ["", "submitted", "0", str(2**31)])
def test_an_invalid_id_is_refused_without_repeating_it(
    client_of: ClientOf,
    world: World,
    patient_id: str,
) -> None:
    response = client_of(world.csr_id).get(PATIENT, params={"patientId": patient_id})

    assert response.status_code == 422
    assert response.json() == INVALID


def test_a_change_must_be_sent_as_json(client_of: ClientOf, world: World) -> None:
    response = client_of(world.manager_id).post(
        RESTRICT,
        content='{"patientId": 1, "vendorId": 1, "reason": "x"}',
        headers={"content-type": "text/plain"},
    )

    assert response.status_code == 415
    assert response.json()["code"] == "not_json"


def test_an_unknown_path_and_method_use_the_same_error_shape(
    client_of: ClientOf,
    world: World,
) -> None:
    client = client_of(world.csr_id)

    missing = client.get("/api/nothing")
    wrong_method = client.get(RESTRICT)

    assert missing.status_code == 404
    assert missing.json() == {"code": "not_found", "message": "Not Found"}
    assert wrong_method.status_code == 405
    assert wrong_method.json() == {"code": "method_not_allowed", "message": "Method Not Allowed"}
    assert wrong_method.headers["allow"] == "POST"
