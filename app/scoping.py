"""Which records a user reaches: those of their company and, for a client user, of their client.

Every query for a patient, claim, appointment or vendor on behalf of a user starts here. A record
belongs to a client through a claim.
"""

from sqlalchemy import Select, select

from app.models import Appointment, Claim, Patient, Vendor
from app.permissions import CurrentUser, Role


def visible_claims(user: CurrentUser) -> Select[tuple[Claim]]:
    claims = select(Claim).where(Claim.company_id == user.company_id)
    if user.role is Role.CSR:
        return claims
    return claims.where(Claim.client_id == user.client_id)


def visible_patients(user: CurrentUser) -> Select[tuple[Patient]]:
    patients = select(Patient).where(Patient.company_id == user.company_id)
    if user.role is Role.CSR:
        return patients
    return patients.where(
        Patient.id.in_(visible_claims(user).with_only_columns(Claim.patient_id)),
    )


def visible_appointments(user: CurrentUser) -> Select[tuple[Appointment]]:
    appointments = select(Appointment).where(Appointment.company_id == user.company_id)
    if user.role is Role.CSR:
        return appointments
    return appointments.where(
        Appointment.claim_id.in_(visible_claims(user).with_only_columns(Claim.id)),
    )


def company_vendors(user: CurrentUser) -> Select[tuple[Vendor]]:
    return select(Vendor).where(Vendor.company_id == user.company_id)
