"""The first patient routes: a minimal view of a patient, and the restriction of a vendor."""

from typing import Annotated

from fastapi import Depends, FastAPI, status
from pydantic import StringConstraints
from sqlalchemy.exc import IntegrityError

from app.access import DatabaseSession, SignedInUser, user_allowed_to
from app.audit import AuditAction, record_audit
from app.errors import ApiError, error_responses, no_access
from app.models import Claim, Patient, PatientRestrictedVendor, Vendor
from app.permissions import Action, CurrentUser
from app.schemas import NO_NUL, PatientIdQuery, RecordId, RequestBody, ResponseBody
from app.scoping import company_vendors, visible_claims, visible_patients


class ClaimView(ResponseBody):
    id: int
    claim_number: str
    status: str
    client_id: int


class PatientView(ResponseBody):
    id: int
    first_name: str
    middle_initial: str | None
    last_name: str
    preferred_language: str
    qa_status: str
    # Those the user may see: a patient can have claims of more than one client.
    claims: list[ClaimView]


class RestrictVendorRequest(RequestBody):
    patient_id: RecordId
    vendor_id: RecordId
    # The BRD gives no limit for the reason. 500 is that of the other patient notes.
    reason: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=NO_NUL),
    ]


class RestrictedVendorView(ResponseBody):
    patient_id: int
    vendor_id: int


def add_patient_routes(app: FastAPI) -> None:
    @app.get(
        "/api/patient/getPatientDetailsByPatientId",
        responses=error_responses(401, 403, 422),
    )
    def get_patient(
        patient_id: PatientIdQuery,
        user: SignedInUser,
        session: DatabaseSession,
    ) -> PatientView:
        patient = session.scalar(visible_patients(user).where(Patient.id == patient_id))
        if patient is None:
            raise no_access()
        claims = session.scalars(
            visible_claims(user).where(Claim.patient_id == patient.id).order_by(Claim.id),
        )
        return PatientView(
            id=patient.id,
            first_name=patient.first_name,
            middle_initial=patient.middle_initial,
            last_name=patient.last_name,
            preferred_language=patient.preferred_language,
            qa_status=patient.qa_status,
            claims=[
                ClaimView(
                    id=claim.id,
                    claim_number=claim.claim_number,
                    status=claim.status,
                    client_id=claim.client_id,
                )
                for claim in claims
            ],
        )

    @app.post(
        "/api/patient/restrictVendor",
        status_code=status.HTTP_201_CREATED,
        responses=error_responses(401, 403, 409, 415, 422),
    )
    def restrict_vendor(
        restriction: RestrictVendorRequest,
        user: Annotated[CurrentUser, Depends(user_allowed_to(Action.RESTRICT_VENDOR))],
        session: DatabaseSession,
    ) -> RestrictedVendorView:
        """Keep a vendor away from a patient. Only a manager may do this."""
        patient = session.scalar(
            visible_patients(user).where(Patient.id == restriction.patient_id),
        )
        vendor = session.scalar(company_vendors(user).where(Vendor.id == restriction.vendor_id))
        if patient is None or vendor is None:
            raise no_access()
        session.add(
            PatientRestrictedVendor(
                patient_id=patient.id,
                vendor_id=vendor.id,
                reason=restriction.reason,
            ),
        )
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            # The databases name the broken rule in different ways, so look for the duplicate
            # itself. A request that added it at the same moment has committed by now.
            key = (restriction.patient_id, restriction.vendor_id)
            if session.get(PatientRestrictedVendor, key) is None:
                raise
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "already_restricted",
                "The vendor is already restricted for this patient.",
            ) from None
        record_audit(
            session,
            company_id=user.company_id,
            actor_user_id=user.id,
            action=AuditAction.CREATE,
            record_type="patient_restricted_vendor",
            record_id=f"{restriction.patient_id}:{restriction.vendor_id}",
        )
        session.commit()
        return RestrictedVendorView(
            patient_id=restriction.patient_id,
            vendor_id=restriction.vendor_id,
        )
