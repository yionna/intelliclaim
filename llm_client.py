"""Small configurable Chat Completions transport; no SDK or implicit credentials."""

from dataclasses import dataclass, field
import json
import math
import os
import queue
import threading
import time
from urllib import error, parse, request

from runtime_limits import DeadlineExceeded, remaining


class ModelError(ValueError):
    """Safe to show to users; never contains headers, API bodies or credentials."""


@dataclass(frozen=True)
class ModelConfig:
    model: str
    base_url: str
    api_key: str = field(default="", repr=False)
    timeout: float = 30
    retries: int = 2
    max_tokens: int = 2048
    temperature: float | None = None

    @classmethod
    def from_env(cls):
        model, url = os.environ.get("MODEL_NAME", "").strip(), os.environ.get("MODEL_BASE_URL", "").strip()
        if not model or not url:
            raise ModelError("Configure MODEL_NAME and MODEL_BASE_URL to run the LLM agent.")
        key = os.environ.get("MODEL_API_KEY", "")
        parsed = parse.urlsplit(url)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or (parsed.scheme != "https" and not (parsed.scheme == "http" and local))):
            raise ModelError("MODEL_BASE_URL must be HTTPS, or HTTP on a local loopback endpoint, without embedded credentials.")
        if not key and not local:
            raise ModelError("MODEL_API_KEY is required for a remote model endpoint.")
        try:
            timeout = float(os.environ.get("MODEL_TIMEOUT_SECONDS", "30"))
            tokens = int(os.environ.get("MODEL_MAX_OUTPUT_TOKENS", "2048"))
            raw_temperature = os.environ.get("MODEL_TEMPERATURE", "").strip()
            temperature = float(raw_temperature) if raw_temperature else None
            if not 0 < timeout <= 60 or not 128 <= tokens <= 8192:
                raise ValueError
            if temperature is not None and (not math.isfinite(temperature) or not 0 <= temperature <= 2):
                raise ValueError
        except ValueError:
            raise ModelError("Invalid model timeout, output-token or temperature setting.") from None
        return cls(model, url.rstrip("/"), key, timeout, max_tokens=tokens, temperature=temperature)


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward credentials or conversation data to a redirect.


class ChatClient:
    def __init__(self, config):
        self.config = config

    def _post(self, payload, timeout):
        headers = {"Content-Type": "application/json",
                   "User-Agent": "IntelliClaim/1.0", "Accept": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = "Bearer " + self.config.api_key
        req = request.Request(self.config.base_url + "/chat/completions",
                              json.dumps(payload, allow_nan=False).encode(), headers, method="POST")
        with request.build_opener(_NoRedirect()).open(req, timeout=timeout) as response:
            body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise ModelError("The model response exceeded the supported size.")
        return json.loads(body)

    def _bounded_post(self, payload, timeout):
        """Bound DNS/body delays too; an abandoned I/O thread is daemon-only."""
        result = queue.Queue(maxsize=1)
        operation = self._post
        def send():
            try:
                result.put((True, operation(payload, timeout)))
            except Exception as exception:
                result.put((False, exception))
        threading.Thread(target=send, daemon=True).start()
        try:
            success, value = result.get(timeout=timeout)
        except queue.Empty:
            raise ModelError("The model request timed out.") from None
        if not success:
            raise value
        return value

    def complete(self, messages, tools, deadline):
        payload = {"model": self.config.model, "messages": messages, "tools": tools,
                   "tool_choice": "auto", "max_completion_tokens": self.config.max_tokens,
                   "stream": False, "store": False}
        if self.config.temperature is not None:
            payload["temperature"] = self.config.temperature
        for attempt in range(self.config.retries+1):
            try:
                response = self._bounded_post(payload, min(self.config.timeout, remaining(deadline)))
                remaining(deadline)
                message = response["choices"][0]["message"]
                if not isinstance(message, dict):
                    raise ValueError
                return message
            except error.HTTPError as exception:
                retry = exception.code in {429, 500, 502, 503, 504}
                if not retry or attempt == self.config.retries:
                    raise ModelError(f"Model API request failed (HTTP {exception.code}).") from None
            except DeadlineExceeded:
                raise
            except ModelError:
                raise
            except (error.URLError, TimeoutError, OSError):
                if attempt == self.config.retries:
                    raise ModelError("The model endpoint could not be reached within its timeout.") from None
            except (ValueError, KeyError, IndexError, TypeError):
                raise ModelError("The model endpoint returned an invalid response.") from None
            time.sleep(min(0.25 * (2**attempt), remaining(deadline)))
        raise ModelError("The model request failed.")
