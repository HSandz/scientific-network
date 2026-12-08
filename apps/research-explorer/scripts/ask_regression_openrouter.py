"""OpenRouter accounting for the in-process dev recorder only."""
from decimal import Decimal, InvalidOperation
import json
from threading import Lock

import httpx

from scientific_network.rag.llm import LLMClient, validate_schema


MODEL = "qwen/qwen3.5-9b"
BASE_URL = "https://openrouter.ai/api/v1"
KEY_ENV = "OPENROUTER_API_KEY"
CAP = Decimal("5")
TOKEN_CAP = 350_000
PROVIDER_SLUG = "primeintellect/flex"
PROVIDER_NAME = "PrimeIntellect"
SERVICE_TIER = "flex"


def request_token_bound(body):
    """Reserve prompt bytes, template overhead and all allowed output tokens."""
    output = body.get("max_tokens")
    if type(output) is not int or output <= 0:
        raise ValueError("a positive max_tokens is required")
    # Qwen uses byte-level tokens. Include schema text and leave room for the
    # provider chat template rather than relying on an average chars/token ratio.
    prompt = json.dumps(
        {key: body[key] for key in ("messages", "response_format") if key in body},
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return len(prompt) + 1024 + output


def receipt_tokens(prompt, completion):
    if type(prompt) is int and type(completion) is int and min(prompt, completion) >= 0:
        return prompt + completion
    return None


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
        self._completion_lock = Lock()
        self.tokens = 0
        self.pending_tokens = {}
        for row in self.receipts:
            if row.get("event") == "sent":
                self.pending_tokens[row["attempt"]] = row["reserved_tokens"]
            elif row.get("event") == "response":
                used = receipt_tokens(row.get("prompt_tokens"), row.get("completion_tokens"))
                if used is not None:
                    self.tokens += used
                    self.pending_tokens.pop(row["attempt"], None)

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
        # One paid completion at a time, including repair and budget accounting.
        with self._completion_lock:
            self.prompt_version = kwargs["prompt_version"]
            return super().complete(**kwargs)

    def _post(self, body):
        if self.stopped:
            raise self.stopped
        if self.cost + self.cost_floor >= CAP:
            self.stop("OpenRouter spend reached the US$5 cap")
        if body.get("model") != MODEL:
            self.stop("OpenRouter request did not select the approved model")
        body = {
            **body,
            "provider": {"order": [PROVIDER_SLUG], "allow_fallbacks": False},
            "service_tier": SERVICE_TIER,
        }
        reserved = request_token_bound(body)
        if self.tokens + sum(self.pending_tokens.values()) + reserved > TOKEN_CAP:
            self.stop("The next OpenRouter request could exceed the 350,000-token cap")
        response_format = body.get("response_format", {})
        schema = response_format.get("json_schema", {}).get("schema")
        request = {
            "turn": self.turn, "attempt": len(self.receipts) + 1,
            "prompt_version": self.prompt_version, "schema_sent": schema is not None,
            "repair_retry": len(body["messages"]) > 2,
            "reserved_tokens": reserved,
        }
        self.store({**request, "event": "sent"})
        self.pending_tokens[request["attempt"]] = reserved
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
            "served_model": payload.get("model"), "served_tier": payload.get("service_tier"),
            "cost_usd": str(amount) if amount is not None else None,
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "parse_failure": parse_failure, "local_schema_valid": schema_valid,
            "finish_reason": choice.get("finish_reason"),
        })
        used = receipt_tokens(usage.get("prompt_tokens"), usage.get("completion_tokens"))
        if used is not None:
            self.tokens += used
            del self.pending_tokens[request["attempt"]]
        if self.cost + self.cost_floor > CAP:
            self.stop("OpenRouter spend exceeded the US$5 cap")
        if response.status_code != 200:
            status = response.status_code
            self.stop(f"OpenRouter returned HTTP {status}", resumable=status in (408, 429) or status >= 500)
        if payload.get("error") or choice.get("finish_reason") == "error":
            self.stop("OpenRouter returned a generation error", resumable=True)
        if payload.get("provider") != PROVIDER_NAME or payload.get("model") != MODEL:
            self.stop("OpenRouter returned a provider or model outside the approved route")
        if payload.get("service_tier") not in (None, SERVICE_TIER):
            self.stop("OpenRouter returned a tier outside the approved flex route")
        if amount is None or used is None:
            self.stop("OpenRouter did not return complete charge and token usage")
        if used > reserved or self.tokens + sum(self.pending_tokens.values()) > TOKEN_CAP:
            self.stop("OpenRouter reported token use beyond its reservation")
        return payload
