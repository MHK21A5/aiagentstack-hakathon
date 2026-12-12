"""Fail-closed HTTP authority provider for the private AgentShield API."""

from __future__ import annotations

from typing import Any

import httpx

from gateway.boundary import Action, Authority


class AuthorityHttpError(RuntimeError):
    """Sanitized authority-service transport or protocol failure."""


class HttpAuthorityProvider:
    def __init__(
        self,
        base_url: str,
        secret: str,
        contract_id: str,
        timeout: float = 3.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._secret = secret
        self._contract_id = contract_id
        self._timeout = timeout

    def __repr__(self) -> str:
        return "<HttpAuthorityProvider>"

    def current(self) -> dict[str, Any]:
        response = self._request(
            "GET",
            f"{self._base_url}/internal/v1/authority/{self._contract_id}/current",
        )
        if response.status_code != 200:
            raise AuthorityHttpError("authority current request was denied")
        self._json_object(response)
        try:
            return Authority.model_validate_json(response.content).model_dump()
        except Exception:
            raise AuthorityHttpError("authority service returned invalid authority") from None

    def claim(self, action: Action) -> bool:
        response = self._request(
            "POST",
            f"{self._base_url}/internal/v1/authority/{self._contract_id}/claim",
            json=action.model_dump(mode="json"),
        )
        if response.status_code == 409:
            return False
        if response.status_code != 200:
            raise AuthorityHttpError("authority claim request was denied")
        payload = self._json_object(response)
        if payload != {"claimed": True}:
            raise AuthorityHttpError("authority claim response was invalid")
        return True

    def _request(self, method: str, url: str, *, json: object | None = None) -> httpx.Response:
        try:
            return httpx.request(
                method,
                url,
                headers={"X-Gateway-Secret": self._secret},
                json=json,
                timeout=self._timeout,
            )
        except Exception:
            raise AuthorityHttpError("authority service request failed") from None

    @staticmethod
    def _json_object(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except Exception:
            raise AuthorityHttpError("authority service returned invalid JSON") from None
        if not isinstance(payload, dict):
            raise AuthorityHttpError("authority service returned invalid JSON")
        return payload
