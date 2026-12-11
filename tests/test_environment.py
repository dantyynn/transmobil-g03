from pydantic import BaseModel, ConfigDict, ValidationError


class HealthCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str


def test_pydantic_validates_model() -> None:
    result = HealthCheck(status="ok")
    assert result.status == "ok"


def test_pydantic_rejects_unknown_fields() -> None:
    try:
        HealthCheck(status="ok", unexpected="value")
    except ValidationError:
        return

    raise AssertionError("Unknown fields should be rejected.")
