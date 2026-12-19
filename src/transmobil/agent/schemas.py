"""Schemas Pydantic des arguments des sept outils TransMobil."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

NonEmptyString = Annotated[str, Field(min_length=1)]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]
PositiveDuration = Annotated[float, Field(gt=0.0)]


class ToolInput(BaseModel):
    """Configuration commune aux arguments des outils."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )


class ResolveStopInput(ToolInput):
    query: NonEmptyString


class GetConditionsInput(ToolInput):
    departure_ts: datetime

    @field_validator("departure_ts")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("departure_ts must include a timezone.")
        return value


class PredictTripInput(ToolInput):
    origin_stop: NonEmptyString
    dest_stop: NonEmptyString
    departure_ts: datetime
    confidence_level: Probability

    @field_validator("departure_ts")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("departure_ts must include a timezone.")
        return value


class CompareRoutesInput(ToolInput):
    origin_stop: NonEmptyString
    dest_stop: NonEmptyString
    departure_ts: datetime

    @field_validator("departure_ts")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("departure_ts must include a timezone.")
        return value


class LatestDepartureInput(ToolInput):
    destination: NonEmptyString
    desired_arrival_ts: datetime
    accepted_risk: Probability
    # Facultatif : sans lui, le service reprend l'arrêt de départ de la conversation.
    origin_stop: NonEmptyString | None = None

    @field_validator("desired_arrival_ts")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("desired_arrival_ts must include a timezone.")
        return value


class ExplainPredictionInput(ToolInput):
    trip_id: NonEmptyString


class ReportFeedbackInput(ToolInput):
    trip_id: NonEmptyString
    actual_duration_min: PositiveDuration
