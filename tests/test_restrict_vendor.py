"""Restricting a vendor: what its audit entry leaves out, and what the database refuses."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Select, event, insert, select
from sqlalchemy.orm import Session

from app.access import SESSION_COOKIE
from app.models import AuditEntry, PatientRestrictedVendor, Vendor
from app.permissions import CurrentUser
from app.scoping import company_vendors
from tests.test_access import restrict
from tests.world import World, open_session


@contextmanager
def just_before_the_insert(act: Callable[[PatientRestrictedVendor], None]) -> Iterator[None]:
    """Run `act` after the route has made its checks and before it writes the restriction."""

    def run(_mapper: Any, _connection: Any, restriction: PatientRestrictedVendor) -> None:
        act(restriction)

    event.listen(PatientRestrictedVendor, "before_insert", run)
    try:
        yield
    finally:
        event.remove(PatientRestrictedVendor, "before_insert", run)


def test_the_audit_entry_holds_neither_the_reason_nor_the_name_of_the_patient(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
) -> None:
    response = restrict(client_of(world.manager_id), world, reason="Private reason")
    assert response.status_code == 201

    # Every column, so that a new one is checked too.
    stored = repr(tuple(session.execute(select(AuditEntry.__table__)).one()))

    assert "patient_restricted_vendor" in stored
    for private in ("Private reason", "First", "Last"):
        assert private not in stored


def test_a_duplicate_that_appears_after_the_checks_is_a_conflict(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
) -> None:
    client = client_of(world.manager_id)

    def restrict_first(_restriction: PatientRestrictedVendor) -> None:
        session.execute(
            insert(PatientRestrictedVendor).values(
                patient_id=world.own.patient_id,
                vendor_id=world.vendor_id,
                reason="First",
            ),
        )
        session.commit()

    with just_before_the_insert(restrict_first):
        response = restrict(client, world)

    assert response.status_code == 409
    assert response.json()["code"] == "already_restricted"
    assert session.scalars(select(PatientRestrictedVendor)).one().reason == "First"
    assert session.scalars(select(AuditEntry)).all() == []


def test_of_two_restrictions_at_the_same_moment_one_is_a_conflict(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    both_are_checking = Barrier(2, timeout=10)

    def wait_for_the_other(user: CurrentUser) -> Select[tuple[Vendor]]:
        both_are_checking.wait()
        return company_vendors(user)

    monkeypatch.setattr("app.patient_api.company_vendors", wait_for_the_other)
    clients = [client_of(world.manager_id), client_of(world.manager_id)]

    with ThreadPoolExecutor(2) as threads:
        responses = list(threads.map(lambda client: restrict(client, world), clients))

    assert sorted(response.status_code for response in responses) == [201, 409]
    assert len(session.scalars(select(PatientRestrictedVendor)).all()) == 1
    assert len(session.scalars(select(AuditEntry)).all()) == 1


def test_another_broken_rule_is_not_reported_as_a_duplicate(
    api: FastAPI,
    session: Session,
    world: World,
) -> None:
    client = TestClient(api, raise_server_exceptions=False)
    client.cookies.set(SESSION_COOKIE, open_session(session, world.manager_id))

    def remove_the_reason(restriction: PatientRestrictedVendor) -> None:
        # The database refuses an empty reason.
        restriction.reason = ""

    with just_before_the_insert(remove_the_reason):
        response = restrict(client, world)

    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert session.scalars(select(PatientRestrictedVendor)).all() == []
    assert session.scalars(select(AuditEntry)).all() == []
