"""A small FastAPI service that forwards prompts to a local Ollama instance."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator


load_dotenv()


class Settings:
    """Application settings sourced from environment variables."""

    def __init__(self) -> None:
        self.ollama_base_url = os.getenv(
            "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
        ).rstrip("/")
        self.ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2:1b").strip()
        self.ollama_timeout_seconds = float(
            os.getenv("OLLAMA_TIMEOUT_SECONDS", "120")
        )


settings = Settings()


class GenerateRequest(BaseModel):
    """Input accepted by POST /generate."""

    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        min_length=1,
        max_length=10_000,
        description="Text prompt to send to the local Ollama model.",
        examples=["Explain APIs in simple words."],
    )
    model: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Optional Ollama model override. Defaults to OLLAMA_MODEL.",
    )

    @field_validator("prompt")
    @classmethod
    def prompt_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Prompt must not be empty or contain only spaces.")
        return value

    @field_validator("model")
    @classmethod
    def model_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Model must not be empty or contain only spaces.")
        return value


app = FastAPI(
    title="Python API Connected to Ollama",
    description=(
        "A small REST API that checks a local Ollama server and forwards prompts "
        "to a locally installed language model."
    ),
    version="1.0.0",
)


async def get_ollama_client() -> AsyncIterator[httpx.AsyncClient]:
    """Provide an HTTP client configured for the local Ollama server."""

    timeout = httpx.Timeout(settings.ollama_timeout_seconds)
    async with httpx.AsyncClient(
        base_url=settings.ollama_base_url,
        timeout=timeout,
    ) as client:
        yield client


def _model_names(payload: dict[str, Any]) -> list[str]:
    """Extract model names from Ollama's /api/tags response safely."""

    models = payload.get("models", [])
    if not isinstance(models, list):
        return []

    names: list[str] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("model")
        if isinstance(name, str) and name:
            names.append(name)
    return names


def _error(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, **extra}}


@app.get("/", tags=["Status"], summary="Check API and Ollama status")
@app.get("/health", tags=["Status"], summary="Check API and Ollama status")
async def health_check(
    client: httpx.AsyncClient = Depends(get_ollama_client),
) -> dict[str, Any]:
    """Return API status plus the connection and configured-model status."""

    result: dict[str, Any] = {
        "status": "ok",
        "service": "python-ollama-api",
        "ollama": {
            "status": "unavailable",
            "base_url": settings.ollama_base_url,
            "model": settings.ollama_model,
            "model_available": None,
            "available_models": [],
        },
    }

    try:
        response = await client.get("/api/tags")
        if response.is_success:
            try:
                payload = response.json()
            except ValueError:
                result["ollama"]["message"] = "Ollama returned invalid JSON."
                return result

            if not isinstance(payload, dict):
                result["ollama"]["message"] = "Ollama returned an unexpected response."
                return result

            names = _model_names(payload)
            result["ollama"].update(
                {
                    "status": "connected",
                    "model_available": settings.ollama_model in names,
                    "available_models": names,
                }
            )
            if settings.ollama_model not in names:
                result["ollama"]["message"] = (
                    f"Model '{settings.ollama_model}' is not installed. "
                    f"Run: ollama pull {settings.ollama_model}"
                )
        else:
            result["ollama"]["message"] = (
                f"Ollama returned HTTP {response.status_code}."
            )
    except httpx.TimeoutException:
        result["ollama"]["message"] = "Timed out while contacting Ollama."
    except httpx.RequestError:
        result["ollama"]["message"] = (
            "Could not connect to Ollama. Make sure Ollama is installed and running."
        )

    return result


@app.post("/generate", tags=["Generation"], summary="Generate a model response")
async def generate_response(
    request: GenerateRequest,
    client: httpx.AsyncClient = Depends(get_ollama_client),
) -> dict[str, Any]:
    """Send a prompt to Ollama and return its generated text as JSON."""

    selected_model = request.model or settings.ollama_model
    ollama_payload = {
        "model": selected_model,
        "prompt": request.prompt,
        "stream": False,
    }

    try:
        response = await client.post("/api/generate", json=ollama_payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=_error(
                "OLLAMA_TIMEOUT",
                "Ollama did not respond before the timeout. Try again or increase OLLAMA_TIMEOUT_SECONDS.",
            ),
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_error(
                "OLLAMA_UNAVAILABLE",
                "Could not connect to Ollama. Start Ollama and try again.",
            ),
        ) from exc

    if response.status_code == 404:
        try:
            upstream_message = response.json().get("error", "Model not found.")
        except (ValueError, AttributeError):
            upstream_message = "Model not found."
        raise HTTPException(
            status_code=status.HTTP_424_FAILED_DEPENDENCY,
            detail=_error(
                "MODEL_NOT_FOUND",
                f"Ollama could not find model '{selected_model}'. Run: ollama pull {selected_model}",
                ollama_message=str(upstream_message),
            ),
        )

    if not response.is_success:
        try:
            upstream_message = response.json().get("error", "Unknown Ollama error.")
        except (ValueError, AttributeError):
            upstream_message = "Unknown Ollama error."
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_error(
                "OLLAMA_UPSTREAM_ERROR",
                f"Ollama returned HTTP {response.status_code}.",
                ollama_message=str(upstream_message),
            ),
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_error(
                "INVALID_OLLAMA_RESPONSE",
                "Ollama returned a response that was not valid JSON.",
            ),
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_error(
                "INVALID_OLLAMA_RESPONSE",
                "Ollama returned an unexpected response format.",
            ),
        )

    generated_text = payload.get("response")
    if not isinstance(generated_text, str) or not generated_text.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_error(
                "EMPTY_MODEL_RESPONSE",
                "Ollama completed the request but returned no generated text.",
            ),
        )

    return {
        "response": generated_text.strip(),
        "model": payload.get("model", selected_model),
        "done": payload.get("done", True),
    }


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> None:
    """Avoid a noisy 404 when opening the API URL in a browser."""
    return None
