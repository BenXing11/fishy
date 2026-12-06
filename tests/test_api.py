import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schema import (
    FAIL_SAFE_TEXT,
    FailSafeResponse,
    Language,
    Source,
    Verdict,
    VerdictResult,
)

client = TestClient(app)


def llm_says(verdict: Verdict, language: Language) -> VerdictResult:
    return VerdictResult(
        verdict=verdict,
        reason="LLM reason.",
        next_step="LLM next step.",
        language=language,
        source=Source.LLM,
    )


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("the API tests must not call a real provider")

    monkeypatch.setattr("app.combine.check_llm", explode)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_check_returns_the_combined_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: llm_says(Verdict.LOOKS_FINE, language),
    )

    response = client.post(
        "/check",
        json={"text": "Please share the OTP you received to verify."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "dont_trust"
    assert body["source"] == "combined"
    assert body["language"] == "en"
    assert set(body) == {"verdict", "reason", "next_step", "language", "source"}


def test_check_returns_the_fail_safe_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: FailSafeResponse(language=language),
    )

    response = client.post("/check", json={"text": "hello", "language": "ta"})

    assert response.status_code == 200
    assert response.json() == {
        "error": "could_not_check",
        "message": FAIL_SAFE_TEXT,
        "language": "ta",
    }


def test_check_answers_in_tamil(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: llm_says(Verdict.LOOKS_FINE, language),
    )

    response = client.post(
        "/check",
        json={"text": "உங்கள் OTP-ஐ பகிரவும்", "language": "ta"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "dont_trust"
    assert body["language"] == "ta"


def test_check_does_not_echo_the_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: llm_says(Verdict.LOOKS_FINE, language),
    )

    response = client.post(
        "/check",
        json={"text": "Please share the OTP. REF-9931 is my reference."},
    )

    assert response.status_code == 200
    assert "REF-9931" not in response.text


def test_check_logs_the_outcome_and_time_but_not_the_message(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: llm_says(Verdict.LOOKS_FINE, language),
    )

    with caplog.at_level("INFO", logger="app.main"):
        response = client.post(
            "/check",
            json={"text": "Your parcel will arrive tomorrow. REF-9931."},
        )

    assert response.status_code == 200
    assert "check done: verdict=looks_fine language=en ms=" in caplog.text
    assert "REF-9931" not in caplog.text


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"text": ""}, id="empty"),
        pytest.param({"text": "   "}, id="blank"),
        pytest.param({}, id="missing"),
        pytest.param({"text": "hello", "language": "fr"}, id="unknown_language"),
        pytest.param({"text": "hello", "extra": 1}, id="extra_field"),
        pytest.param({"text": "a" * 4001}, id="too_long"),
    ],
)
def test_check_rejects_bad_requests(payload: dict[str, object]) -> None:
    response = client.post("/check", json=payload)

    assert response.status_code == 422
