"""How integrations reach a DLPilot decision: over HTTP or in-process.

``HttpInspector`` posts to a running API (``DLPILOT_API_URL``, key in
``DLPILOT_API_KEY``). ``LocalInspector`` builds the FastAPI app in-process,
which is handy for demos and tests. Both expose ``inspect(payload) -> dict``
and ``inspect_file(payload) -> dict`` with the ``/v1/inspect`` contract.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class InspectorError(RuntimeError):
    """``status`` is the HTTP status for a refused request, None when unreachable."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class HttpInspector:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout: float = 15.0):
        self.base_url = (base_url or os.getenv("DLPILOT_API_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("DLPILOT_API_KEY", "")
        self.timeout = timeout
        if not self.base_url.lower().startswith(("http://", "https://")):
            raise ValueError("DLPILOT_API_URL must be http(s)")

    def _post(self, path: str, payload: dict) -> dict:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        request = urllib.request.Request(self.base_url + path, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise InspectorError(f"DLPilot API error {exc.code}", status=exc.code) from exc
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise InspectorError(f"DLPilot API unreachable: {type(exc).__name__}") from exc

    def inspect(self, payload: dict) -> dict:
        return self._post("/v1/inspect", payload)

    def inspect_file(self, payload: dict) -> dict:
        return self._post("/v1/inspect-file", payload)


class LocalInspector:
    def __init__(self, app=None, api_key: str | None = None):
        from fastapi.testclient import TestClient

        if app is None:
            from ..api.server import create_app
            app = create_app()
        self.client = TestClient(app)
        key = api_key if api_key is not None else os.getenv("DLPILOT_API_KEY", "")
        self.headers = {"X-API-Key": key} if key else {}

    def _post(self, path: str, payload: dict) -> dict:
        response = self.client.post(path, json=payload, headers=self.headers)
        if response.status_code >= 400:
            raise InspectorError(f"DLPilot API error {response.status_code}", status=response.status_code)
        return response.json()

    def inspect(self, payload: dict) -> dict:
        return self._post("/v1/inspect", payload)

    def inspect_file(self, payload: dict) -> dict:
        return self._post("/v1/inspect-file", payload)


def default_inspector():
    return HttpInspector() if os.getenv("DLPILOT_API_URL", "").strip() else LocalInspector()


from ..agents.rbac import DECISION_SEVERITY as SEVERITY  # one decision ordering for the whole package


def strictest(decisions) -> str:
    decisions = [d for d in decisions if d]
    return max(decisions, key=lambda d: SEVERITY.get(d, 2)) if decisions else "allow"
