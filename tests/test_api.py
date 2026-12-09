"""Automated API tests using a mock Ollama HTTP server."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture(autouse=True)
def reset_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.settings, "ollama_base_url", "http://ollama.test")
    monkeypatch.setattr(main.settings, "ollama_model", "llama3.2:1b")
    monkeypatch.setattr(main.settings, "ollama_timeout_seconds", 5.0)
    yield
    main.app.dependency_overrides.clear()


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> TestClient:
    transport = httpx.MockTransport(handler)

    async def override_ollama_client():
        async with httpx.AsyncClient(
            base_url="http://ollama.test",
            transport=transport,
            timeout=5.0,
        ) as client:
            yield client

    main.app.dependency_overrides[main.get_ollama_client] = override_ollama_client
    return TestClient(main.app)


def test_health_reports_connected_and_model_available() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={"models": [{"name": "llama3.2:1b", "model": "llama3.2:1b"}]},
        )

    with make_client(handler) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["ollama"]["status"] == "connected"
    assert body["ollama"]["model_available"] is True
    assert "llama3.2:1b" in body["ollama"]["available_models"]


def test_root_is_an_alias_for_health() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": []})

    with make_client(handler) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert response.json()["service"] == "python-ollama-api"
    assert response.json()["ollama"]["model_available"] is False


def test_health_reports_ollama_unavailable_without_crashing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with make_client(handler) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["ollama"]["status"] == "unavailable"
    assert "Could not connect" in response.json()["ollama"]["message"]


def test_generate_sends_non_streaming_request_and_returns_model_text() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/generate"
        import json

        payload: dict[str, Any] = json.loads(request.content)
        assert payload["model"] == "llama3.2:1b"
        assert payload["prompt"] == "Explain APIs simply."
        assert payload["stream"] is False
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:1b",
                "response": "An API lets software communicate.",
                "done": True,
            },
        )

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "  Explain APIs simply.  "})

    assert response.status_code == 200
    assert response.json() == {
        "response": "An API lets software communicate.",
        "model": "llama3.2:1b",
        "done": True,
    }


def test_generate_allows_model_override() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        import json

        payload = json.loads(request.content)
        assert payload["model"] == "qwen2.5:1.5b"
        return httpx.Response(
            200,
            json={"model": "qwen2.5:1.5b", "response": "Hello!", "done": True},
        )

    with make_client(handler) as client:
        response = client.post(
            "/generate",
            json={"prompt": "Say hello", "model": " qwen2.5:1.5b "},
        )

    assert response.status_code == 200
    assert response.json()["model"] == "qwen2.5:1.5b"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"prompt": ""},
        {"prompt": "   "},
        {"prompt": 123},
        {"prompt": "valid", "unexpected": "field"},
    ],
)
def test_generate_rejects_missing_or_invalid_prompt(body: dict[str, Any]) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("Ollama must not be called for an invalid request")

    with make_client(handler) as client:
        response = client.post("/generate", json=body)

    assert response.status_code == 422


def test_generate_maps_missing_model_to_424() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'llama3.2:1b' not found"})

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "Hello"})

    assert response.status_code == 424
    assert response.json()["detail"]["error"]["code"] == "MODEL_NOT_FOUND"


def test_generate_maps_unreachable_ollama_to_503() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "Hello"})

    assert response.status_code == 503
    assert response.json()["detail"]["error"]["code"] == "OLLAMA_UNAVAILABLE"


def test_generate_maps_timeout_to_504() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "Hello"})

    assert response.status_code == 504
    assert response.json()["detail"]["error"]["code"] == "OLLAMA_TIMEOUT"


def test_generate_handles_invalid_upstream_json() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "Hello"})

    assert response.status_code == 502
    assert response.json()["detail"]["error"]["code"] == "INVALID_OLLAMA_RESPONSE"


def test_generate_handles_empty_model_response() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"response": "   "})

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "Hello"})

    assert response.status_code == 502
    assert response.json()["detail"]["error"]["code"] == "EMPTY_MODEL_RESPONSE"


def test_generate_maps_other_ollama_errors_to_502() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "internal error"})

    with make_client(handler) as client:
        response = client.post("/generate", json={"prompt": "Hello"})

    assert response.status_code == 502
    assert response.json()["detail"]["error"]["code"] == "OLLAMA_UPSTREAM_ERROR"
