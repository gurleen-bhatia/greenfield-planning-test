"""The parts that request and response bodies share. Names are in camel case, as in the BRD."""

from typing import Annotated

from fastapi import Query
from pydantic import AliasGenerator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

# The largest value of an integer column. PostgreSQL fails on a larger one.
MAX_ID = 2**31 - 1
# PostgreSQL cannot store the character NUL in a text.
NO_NUL = r"^[^\x00]*$"

RecordId = Annotated[int, Field(ge=1, le=MAX_ID)]
PatientIdQuery = Annotated[int, Query(alias="patientId", ge=1, le=MAX_ID)]
AppointmentIdQuery = Annotated[int, Query(alias="appointmentId", ge=1, le=MAX_ID)]


class RequestBody(BaseModel):
    """Refuses a field it does not know."""

    model_config = ConfigDict(
        extra="forbid",
        alias_generator=AliasGenerator(validation_alias=to_camel),
    )


class ResponseBody(BaseModel):
    model_config = ConfigDict(alias_generator=AliasGenerator(serialization_alias=to_camel))
