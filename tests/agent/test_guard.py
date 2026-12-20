from transmobil.agent.guard import allowed_numbers, numbers_in, unsupported_numbers


def test_numbers_in_handles_comma_and_ignores_list_markers():
    assert numbers_in("Entre 28,5 et 52 min.") == [28.5, 52.0]
    assert numbers_in("1. Ligne A\n2) Ligne B") == []


def test_numbers_from_tools_and_user_are_allowed():
    allowed = allowed_numbers(["Je pars à 7h30"], [{"q50_min": 35.0, "lower_bound_min": 28.04}])
    assert unsupported_numbers("Départ 7h30, environ 35 min (28 au mieux).", allowed) == []


def test_invented_number_is_detected():
    allowed = allowed_numbers([], [{"q50_min": 35.0}])
    assert unsupported_numbers("Comptez 45 minutes.", allowed) == [45.0]


def test_probability_can_be_announced_as_percent():
    allowed = allowed_numbers([], [{"confidence_level": 0.9}])
    assert unsupported_numbers("avec 90 % de confiance", allowed) == []


def test_digits_inside_iso_dates_are_allowed():
    allowed = allowed_numbers([], [{"latest_departure_ts": "2026-12-15T07:25:00+00:00"}])
    assert unsupported_numbers("Partez à 07:25 le 15/12.", allowed) == []


def test_truncated_tool_value_is_allowed_but_invented_one_is_not():
    allowed = allowed_numbers([], [{"predicted_duration_min": 31.61}])
    assert unsupported_numbers("Comptez 31 minutes de trajet", allowed) == []
    assert unsupported_numbers("Comptez 32 minutes de trajet", allowed) == []
    assert unsupported_numbers("Comptez 35 minutes de trajet", allowed) == [35.0]
