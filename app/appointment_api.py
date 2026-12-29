"""The first appointment route: a minimal view of an appointment."""

from datetime import datetime

from fastapi import FastAPI

from app.access import DatabaseSession, SignedInUser
from app.errors import error_responses, no_access
from app.models import Appointment
from app.schemas import AppointmentIdQuery, ResponseBody
from app.scoping import visible_appointments


class AppointmentView(ResponseBody):
    id: int
    file_number: str
    patient_id: int
    claim_id: int
    # In UTC. The timezone is the one to show it in.
    scheduled_at: datetime
    timezone: str
    transport_status: str | None
    interpretation_status: str | None
    sub_status: str | None
    draft_status: str | None


def add_appointment_routes(app: FastAPI) -> None:
    @app.get(
        "/api/appointment/getAppointmentDetailsById",
        responses=error_responses(401, 403, 422),
    )
    def get_appointment(
        appointment_id: AppointmentIdQuery,
        user: SignedInUser,
        session: DatabaseSession,
    ) -> AppointmentView:
        appointment = session.scalar(
            visible_appointments(user).where(Appointment.id == appointment_id),
        )
        if appointment is None:
            raise no_access()
        return AppointmentView(
            id=appointment.id,
            file_number=appointment.file_number,
            patient_id=appointment.patient_id,
            claim_id=appointment.claim_id,
            scheduled_at=appointment.scheduled_at,
            timezone=appointment.timezone,
            transport_status=appointment.transport_status,
            interpretation_status=appointment.interpretation_status,
            sub_status=appointment.sub_status,
            draft_status=appointment.draft_status,
        )
