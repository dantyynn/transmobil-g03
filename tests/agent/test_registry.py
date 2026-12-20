from datetime import UTC, datetime

import pytest

from transmobil.agent import FakeBackend, ToolError, ToolRegistry

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


@pytest.fixture
def registry() -> ToolRegistry:
    return ToolRegistry(FakeBackend(), clock=lambda: NOW)


def test_seven_strict_specs(registry):
    specs = registry.specs()
    assert len(specs) == 7
    for spec in specs:
        assert spec["description"]
        assert spec["parameters"]["additionalProperties"] is False
        assert spec["parameters"]["required"]


def test_dict_arguments_with_iso_date_are_accepted_despite_strict_mode(registry):
    model, err = registry.validate(
        "predict_trip",
        {
            "origin_stop": "Parcelles",
            "dest_stop": "Sandaga",
            "departure_ts": "2026-12-16T07:30:00+00:00",
            "confidence_level": 0.9,
        },
    )
    assert err is None and model is not None


@pytest.mark.parametrize(
    "args",
    [
        {
            "origin_stop": "A",
            "dest_stop": "B",
            "departure_ts": "2026-12-16T07:30:00",
            "confidence_level": 0.9,
        },  # pas de fuseau
        {
            "origin_stop": "A",
            "dest_stop": "B",
            "departure_ts": "2026-12-16T07:30:00+00:00",
            "confidence_level": 1.5,
        },  # hors [0, 1]
        {"origin_stop": "A", "dest_stop": "B", "departure_ts": "2026-12-16T07:30:00+00:00"},
        {
            "origin_stop": "A",
            "dest_stop": "B",
            "departure_ts": "2026-12-16T07:30:00+00:00",
            "confidence_level": 0.9,
            "admin": True,
        },  # champ en trop
    ],
)
def test_invalid_arguments_give_actionable_error(registry, args):
    model, err = registry.validate("predict_trip", args)
    assert model is None and err is not None
    assert "predict_trip" in err and "réessaie" in err


def test_unknown_tool(registry):
    model, err = registry.validate("drop_table", {})
    assert model is None and "inconnu" in err


def test_past_date_is_rejected(registry):
    model, _ = registry.validate(
        "predict_trip",
        {
            "origin_stop": "Parcelles",
            "dest_stop": "Sandaga",
            "departure_ts": "2026-12-01T07:30:00+00:00",
            "confidence_level": 0.9,
        },
    )
    with pytest.raises(ToolError, match="passé"):
        registry.execute("predict_trip", model)


def test_unknown_and_ambiguous_stops_raise(registry):
    base = {
        "dest_stop": "Sandaga",
        "departure_ts": "2026-12-16T07:30:00+00:00",
        "confidence_level": 0.9,
    }
    for stop, expected in (("Atlantide", "introuvable"), ("Marché", "ambigu")):
        model, _ = registry.validate("predict_trip", {"origin_stop": stop, **base})
        with pytest.raises(ToolError, match=expected):
            registry.execute("predict_trip", model)
