from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


def make_app(settings: Settings):  # type: ignore[no-untyped-def]
    return create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
    )


def test_health_returns_ok() -> None:
    with TestClient(make_app(Settings(_env_file=None))) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_allows_configured_origin_only() -> None:
    settings = Settings(cors_origins=["http://allowed.example"])
    with TestClient(make_app(settings)) as client:
        allowed = client.get("/api/health", headers={"Origin": "http://allowed.example"})
        denied = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert allowed.headers["access-control-allow-origin"] == "http://allowed.example"
    assert "access-control-allow-origin" not in denied.headers


def test_unknown_route_returns_404() -> None:
    with TestClient(make_app(Settings(_env_file=None))) as client:
        assert client.get("/api/nope").status_code == 404
