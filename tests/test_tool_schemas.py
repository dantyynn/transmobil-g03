import pytest
from pydantic import ValidationError

from transmobil.agent.schemas import (
    CompareRoutesInput,
    ExplainPredictionInput,
    GetConditionsInput,
    LatestDepartureInput,
    PredictTripInput,
    ReportFeedbackInput,
    ResolveStopInput,
)


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (ResolveStopInput, '{"query": "Gare Petersen"}'),
        (GetConditionsInput, '{"departure_ts": "2026-12-10T08:00:00+00:00"}'),
        (
            PredictTripInput,
            '{"origin_stop": "Parcelles", "dest_stop": "Plateau", '
            '"departure_ts": "2026-12-10T08:00:00+00:00", '
            '"confidence_level": 0.9}',
        ),
        (
            CompareRoutesInput,
            '{"origin_stop": "Parcelles", "dest_stop": "Plateau", '
            '"departure_ts": "2026-12-10T08:00:00+00:00"}',
        ),
        (
            LatestDepartureInput,
            '{"destination": "Plateau", '
            '"desired_arrival_ts": "2026-12-10T09:00:00+00:00", '
            '"accepted_risk": 0.1}',
        ),
        (ExplainPredictionInput, '{"trip_id": "TRIP-001"}'),
        (
            ReportFeedbackInput,
            '{"trip_id": "TRIP-001", "actual_duration_min": 42.5}',
        ),
    ],
)
def test_valid_tool_inputs(model: type, payload: str) -> None:
    result = model.model_validate_json(payload)
    assert result is not None


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (
            PredictTripInput,
            '{"origin_stop": "A", "dest_stop": "B", '
            '"departure_ts": "2026-12-10T08:00:00+00:00", '
            '"confidence_level": 1.5}',
        ),
        (
            GetConditionsInput,
            '{"departure_ts": "2026-12-10T08:00:00"}',
        ),
        (
            ResolveStopInput,
            '{"query": "Plateau", "admin": true}',
        ),
        (
            ReportFeedbackInput,
            '{"trip_id": "TRIP-001", "actual_duration_min": 0}',
        ),
    ],
)
def test_invalid_tool_inputs(model: type, payload: str) -> None:
    with pytest.raises(ValidationError):
        model.model_validate_json(payload)
