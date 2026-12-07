"""OpenRouter accounting for the in-process dev recorder only."""
from decimal import Decimal, InvalidOperation
import json

import httpx

from scientific_network.rag.llm import LLMClient, validate_schema


MODEL = "qwen/qwen3.5-9b"
BASE_URL = "https://openrouter.ai/api/v1"
KEY_ENV = "OPENROUTER_API_KEY"
CAP = Decimal("5")


class RecordingStopped(RuntimeError):
    def __init__(self, message, *, resumable=False):
        super().__init__(message)
        self.resumable = resumable


def dollars(value):
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


class OpenRouterRecorder(LLMClient):
    """Keep the Navigator's completion and repair path, recording each paid attempt."""

    def __init__(self, config, *, key, ledger, previous=(), transport=None):
        super().__init__(config, transport=transport)
        self.key = key
        self.ledger = ledger
        self.receipts = list(previous)
        self.turn = None
        self.stopped = None
        self.cost_floor = Decimal(0)
        self.cost = sum((Decimal(row["cost_usd"]) for row in previous if row.get("cost_usd") is not None), Decimal(0))
        self.prompt_version = None

    def safe_json(self, value):
        return json.dumps(value, ensure_ascii=False).replace(self.key, "[REDACTED]")

    def store(self, row):
        line = self.safe_json(row)
        print(line, file=self.ledger, flush=True)
        self.receipts.append(json.loads(line))

    def stop(self, message, *, resumable=False):
        self.stopped = RecordingStopped(message, resumable=resumable)
        raise self.stopped from None

    def key_usage(self):
        """A key-level cross-check, also used after an interrupted POST."""
        try:
            response = self._http.get("/key")
            response.raise_for_status()
            usage = dollars(response.json(parse_float=Decimal)["data"]["usage"])
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            usage = None
        if usage is None:
            self.stop("OpenRouter key usage could not be verified")
        return usage

    def complete(self, **kwargs):
        self.prompt_version = kwargs["prompt_version"]
        return super().complete(**kwargs)

    def _post(self, body):
        if self.stopped:
            raise self.stopped
        if self.cost + self.cost_floor >= CAP:
            self.stop("OpenRouter spend reached the US$5 cap")
        response_format = body.get("response_format", {})
        schema = response_format.get("json_schema", {}).get("schema")
        request = {
            "turn": self.turn, "attempt": len(self.receipts) + 1,
            "prompt_version": self.prompt_version, "schema_sent": schema is not None,
            "repair_retry": len(body["messages"]) > 2,
        }
        self.store({**request, "event": "sent"})
        try:
            response = self._http.post("/chat/completions", json=body)
        except httpx.HTTPError as exc:
            self.store({**request, "event": "transport_error", "error": type(exc).__name__})
            self.stop(f"OpenRouter connection interrupted ({type(exc).__name__})", resumable=True)
        try:
            payload = response.json(parse_float=Decimal)
            # Scrub echoes before they reach the planner, repair prompt, or disk.
            payload = json.loads(json.dumps(payload, default=str).replace(self.key, "[REDACTED]"))
            if not isinstance(payload, dict):
                payload = {}
        except ValueError:
            payload = {}
        usage = payload.get("usage") or {}
        amount = dollars(usage.get("cost"))
        if amount is not None:
            self.cost += amount
        choice = (payload.get("choices") or [{}])[0]
        raw = (choice.get("message") or {}).get("content") or ""
        parse_failure = schema_valid = None
        if schema is not None and response.status_code == 200 and not payload.get("error"):
            try:
                parsed = json.loads(raw)
            except (ValueError, TypeError):
                parse_failure, schema_valid = True, False
            else:
                parse_failure, schema_valid = False, not validate_schema(parsed, schema)
        self.store({
            **request, "event": "response", "http_status": response.status_code,
            "generation_id": payload.get("id"), "served_provider": payload.get("provider"),
            "served_model": payload.get("model"), "cost_usd": str(amount) if amount is not None else None,
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "parse_failure": parse_failure, "local_schema_valid": schema_valid,
            "finish_reason": choice.get("finish_reason"),
        })
        if self.cost + self.cost_floor > CAP:
            self.stop("OpenRouter spend exceeded the US$5 cap")
        if response.status_code != 200:
            status = response.status_code
            self.stop(f"OpenRouter returned HTTP {status}", resumable=status in (408, 429) or status >= 500)
        if payload.get("error") or choice.get("finish_reason") == "error":
            self.stop("OpenRouter returned a generation error", resumable=True)
        if amount is None:
            self.stop("OpenRouter did not return a charge for a completion")
        return payload
