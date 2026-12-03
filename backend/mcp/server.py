"""Local MCP adapter for a single, explicitly delegated PerX claim.

Run with PERX_AGENT_TOKEN set to the short-lived token issued by PerX.
Only the JSON-RPC transport writes to stdout.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlsplit

import httpx
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

server = FastMCP("perx_mcp")
DEFAULT_API_URL = "https://api.perx.it/api/v1"


class QuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = Field(min_length=1, max_length=4000, description="Questione da sottoporre al perito.")
    evidence: dict[str, Any] | list[Any] | None = Field(default=None, description="Elementi a supporto della questione.")
    recommendation: str | None = Field(default=None, max_length=4000, description="Eventuale raccomandazione, non un'azione approvata.")


def _configuration() -> tuple[str, str]:
    token = os.environ.get("PERX_AGENT_TOKEN", "").strip()
    if not token:
        raise ValueError("Impostare PERX_AGENT_TOKEN con una delega PerX valida.")
    url = os.environ.get("PERX_AGENT_API_URL", DEFAULT_API_URL).rstrip("/")
    parsed = urlsplit(url)
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (parsed.scheme != "https" and not local_http) or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("PERX_AGENT_API_URL deve essere un URL HTTPS valido, o HTTP su localhost.")
    return url, token


async def _request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    base_url, token = _configuration()
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.request(method, f"{base_url}/agent/{path}", headers={"Authorization": f"Bearer {token}"}, json=payload)
        if response.status_code in (401, 403):
            raise ValueError("Delega non valida o scaduta: richiederne una nuova al perito.")
        if response.is_error or response.is_redirect:
            raise ValueError(f"La richiesta PerX non è riuscita (HTTP {response.status_code}).")
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Risposta PerX non valida.")
        return result
    except httpx.RequestError as exc:
        raise ValueError("Impossibile raggiungere il servizio PerX.") from exc


@server.tool(name="perx_get_delegated_claim", annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True})
async def get_delegated_claim() -> dict[str, Any]:
    """Legge il riepilogo della sola pratica delegata: id, riferimenti, compagnia, stato e assicurato."""
    return await _request("GET", "claim")


@server.tool(name="perx_open_question", annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True})
async def open_question(question: QuestionInput) -> dict[str, Any]:
    """Apre una questione per il perito della pratica delegata; restituisce id, stato e id della pratica."""
    return await _request("POST", "questions", question.model_dump(exclude_none=True))


if __name__ == "__main__":
    server.run(transport="stdio")
