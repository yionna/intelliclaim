"""Small configurable Chat Completions transport; no SDK or implicit credentials."""

from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
import queue
import re
import random
import threading
import time
from urllib import error, parse, request

from runtime_limits import DeadlineExceeded, remaining


class ModelError(ValueError):
    """Safe to show to users; never contains headers, API bodies or credentials."""


class ModelHTTPError(ModelError):
    """Only allowlisted provider metadata and application-authored descriptions."""

    def __init__(self, status, *, provider_code=None, provider_type=None, parameter=None, description=None, retry_after=None):
        self.status = status
        self.provider_code = provider_code
        self.provider_type = provider_type
        self.parameter = parameter
        self.retry_after = retry_after
        parts = [f"HTTP {status}"]
        for name, value in (("code", provider_code), ("type", provider_type), ("parameter", parameter)):
            if value:
                parts.append(f"{name}={value}")
        super().__init__("Model API request failed (" + "; ".join(parts) + ")." +
                         (" " + description if description else ""))


# A regex-shaped arbitrary provider value could itself be a secret. Never echo it.
ERROR_CODES = frozenset({
    "invalid_request_error", "invalid_request", "unsupported_parameter", "unknown_parameter",
    "invalid_parameter", "invalid_value", "tool_use_failed", "json_validate_failed",
    "model_not_found", "invalid_api_key", "authentication_error", "permission_error",
    "rate_limit_exceeded", "rate_limit_error", "insufficient_quota", "context_length_exceeded",
    "model_permission_blocked_org", "model_permission_blocked_project", "server_error",
    "service_unavailable", "internal_server_error",
})
REQUEST_FIELDS = frozenset({"model", "messages", "tools", "tool_choice", "max_completion_tokens",
                            "max_tokens", "stream", "store", "temperature", "parallel_tool_calls",
                            "response_format", "reasoning_effort", "reasoning_format"})
ERROR_BODY_LIMIT = 16_384
ERROR_ENTRY_LIMIT = 8
# Explicit Workers AI / AI Gateway codes, never arbitrary provider identifiers.
NUMERIC_ERROR_CODES = frozenset({3003, 3006, 3007, 3036, 3040, 5004, 5007, 7003})


def _error_code(value):
    if isinstance(value, str):
        if value in ERROR_CODES:
            return value
        return {str(code): code for code in NUMERIC_ERROR_CODES}.get(value)
    return value if type(value) is int and value in NUMERIC_ERROR_CODES else None


def _parameter_root(value):
    if isinstance(value, str):
        root = re.match(r"/?([a-z_]+)(?:$|[.\[/])", value)
        if root and root.group(1) in REQUEST_FIELDS:
            return root.group(1)  # No arbitrary nested paths/values are retained.
    return None


def _content_type_mismatch(message):
    return (isinstance(message, str) and "type mismatch" in message.lower()
            and re.search(r"(?:/messages/[0-9]+/content|messages\[[0-9]+\]\.content)(?:$|[\s'\":,])", message) is not None)


def _provider_error_details(document):
    """Select one useful entry without mixing metadata from separate errors."""
    if not isinstance(document, dict):
        return None
    candidates = [document["error"]] if isinstance(document.get("error"), dict) else []
    if isinstance(document.get("errors"), list):
        candidates.extend(document["errors"][:ERROR_ENTRY_LIMIT-len(candidates)])
    fallback = None
    for details in candidates:
        if not isinstance(details, dict):
            continue
        if fallback is None:
            fallback = details
        if (_error_code(details.get("code")) is not None
                or isinstance(details.get("type"), str) and details["type"] in ERROR_CODES
                or _parameter_root(details.get("param"))
                or _content_type_mismatch(details.get("message"))):
            return details
    return fallback


def _cooldown(exception):
    """Keep parsed seconds only. Never retain/echo arbitrary header values."""
    if exception.code not in {429, 500, 502, 503, 504}:
        return None
    def header(name):
        headers = exception.headers or {}
        value = headers.get(name) or headers.get(name.title())
        return value.strip() if isinstance(value, str) and len(value) <= 128 else ""
    value = header("retry-after")
    if value:
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            return min(float(value), 31_536_000)
        try:
            timestamp = parsedate_to_datetime(value)
            if timestamp.tzinfo is not None:
                return max(0, min(timestamp.astimezone(timezone.utc).timestamp()-time.time(), 31_536_000))
        except (ValueError, TypeError, OverflowError):
            pass
    # These duration headers have documented Groq semantics. Requests are DAILY,
    # tokens are per minute; only use a reset for a demonstrably exhausted quota.
    if parse.urlsplit(exception.url).hostname != "api.groq.com":
        return None
    delays = []
    for dimension in ("tokens", "requests"):
        if header("x-ratelimit-remaining-"+dimension) != "0":
            continue
        duration = header("x-ratelimit-reset-"+dimension)
        match = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?", duration)
        if match and any(match.groups()):
            delays.append(min(sum(float(v or 0)*scale for v, scale in zip(match.groups(), (3600, 60, 1))), 31_536_000))
    return max(delays) if delays else None


def _safe_http_error(exception, *, read_body=True):
    code = kind = parameter = None
    description = None
    try:
        retry_after = _cooldown(exception)
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        retry_after = None  # Unusable hints cannot bypass retry/deadline caps.
    try:
        if not read_body:
            return ModelHTTPError(exception.code, retry_after=retry_after)
        body = exception.read(ERROR_BODY_LIMIT+1)
        if not body:
            return ModelHTTPError(exception.code, retry_after=retry_after)
        if len(body) > ERROR_BODY_LIMIT:
            return ModelHTTPError(exception.code, retry_after=retry_after, description="Provider error details exceeded the diagnostic size limit and were withheld.")
        document = json.loads(body)
        details = _provider_error_details(document)
        if not isinstance(details, dict):
            return ModelHTTPError(exception.code, retry_after=retry_after)
        code = _error_code(details.get("code"))
        value = details.get("type")
        kind = value if isinstance(value, str) and value in ERROR_CODES else None
        parameter = _parameter_root(details.get("param"))
        message = details.get("message")
        message = message.lower() if isinstance(message, str) else ""
        unsupported = code in {"unsupported_parameter", "unknown_parameter"} or any(word in message for word in
                          ("unsupported", "not supported", "unknown parameter", "not permitted", "not allowed", "unexpected field"))
        if unsupported and parameter is None:
            # Recognise only quoted known field names, not surrounding provider text.
            fields = {match.group(1) for match in re.finditer(r"['\"]([a-z_]+)['\"]", message)} & REQUEST_FIELDS
            if len(fields) == 1:
                parameter = fields.pop()
        if _content_type_mismatch(details.get("message")):
            parameter = "messages"
            description = "Provider rejected assistant message content type; original details were withheld."
        elif code == "tool_use_failed":
            description = "Provider could not generate a valid tool call; generated content was withheld."
        elif code == "json_validate_failed":
            description = "Provider could not produce valid structured output; generated content was withheld."
        elif unsupported and parameter:
            description = "Provider reports an unsupported request parameter."
            if parameter == "store":
                description += " If this endpoint rejects store, explicitly set MODEL_SEND_STORE=false to omit it; no automatic retry or parameter removal was performed."
        elif parameter in {"tools", "tool_choice", "messages"}:
            description = "Provider rejected the indicated tool or conversation field; original descriptions and values were withheld."
        elif code in {"context_length_exceeded", "rate_limit_exceeded", "rate_limit_error"}:
            description = "Provider reported a context or rate limit."
        elif kind == "invalid_request_error" or code in {"invalid_request", "invalid_parameter", "invalid_value"}:
            description = "Provider rejected the request format or parameters; original details were withheld."
        else:
            description = "Provider error details were withheld; no safe recognized description was available."
    except Exception:
        # Malformed/HTML bodies, invalid encodings and read failures are never echoed.
        description = "Provider error details were unavailable or not recognized safely."
    finally:
        try:
            exception.close()
        except Exception:
            pass  # Cleanup cannot replace the sanitized failure with raw provider/I/O details.
    return ModelHTTPError(exception.code, provider_code=code, provider_type=kind,
                          parameter=parameter, description=description, retry_after=retry_after)


@dataclass(frozen=True)
class ModelConfig:
    model: str
    base_url: str
    api_key: str = field(default="", repr=False)
    timeout: float = 30
    retries: int = 2
    max_tokens: int = 2048
    temperature: float | None = None
    send_store: bool = True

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
            raw_send_store = os.environ.get("MODEL_SEND_STORE", "true").strip().lower()
            if raw_send_store not in {"true", "false"}:
                raise ValueError
            if not 0 < timeout <= 60 or not 128 <= tokens <= 8192:
                raise ValueError
            if temperature is not None and (not math.isfinite(temperature) or not 0 <= temperature <= 2):
                raise ValueError
        except ValueError:
            raise ModelError("Invalid model timeout, output-token, temperature or MODEL_SEND_STORE setting.") from None
        return cls(model, url.rstrip("/"), key, timeout, max_tokens=tokens, temperature=temperature,
                   send_store=raw_send_store == "true")


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward credentials or conversation data to a redirect.


class ChatClient:
    def __init__(self, config):
        self.config = config
        self.last_diagnostics = {}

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
            except error.HTTPError as exception:
                # Read error bodies within the same bounded I/O worker, never on the caller thread.
                result.put((False, _safe_http_error(exception)))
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

    def complete(self, messages, tools, deadline, *, tool_choice="auto"):
        self.last_diagnostics = {}
        if tool_choice != "auto":
            names = {tool["function"]["name"] for tool in tools}
            if (not isinstance(tool_choice, dict) or set(tool_choice) != {"type", "function"}
                    or tool_choice.get("type") != "function" or not isinstance(tool_choice.get("function"), dict)
                    or set(tool_choice["function"]) != {"name"}
                    or not isinstance(tool_choice["function"]["name"], str)
                    or tool_choice["function"]["name"] not in names):
                raise ModelError("Tool choice must be auto or a named function from the supplied tools.")
        payload = {"model": self.config.model, "messages": messages, "tools": tools,
                   "tool_choice": tool_choice, "max_completion_tokens": self.config.max_tokens,
                   "stream": False}
        if self.config.send_store:
            payload["store"] = False
        if self.config.temperature is not None:
            payload["temperature"] = self.config.temperature
        for attempt in range(self.config.retries+1):
            self.last_diagnostics["attempts"] = attempt+1
            delay = 0.25 * (2**attempt)
            try:
                response = self._bounded_post(payload, min(self.config.timeout, remaining(deadline)))
                remaining(deadline)
                message = response["choices"][0]["message"]
                if not isinstance(message, dict):
                    raise ValueError
                self.last_diagnostics.update(
                    content_type=("absent" if "content" not in message else "null" if message["content"] is None
                                  else "string" if isinstance(message["content"], str) else "other"),
                    content_present=isinstance(message.get("content"), str) and bool(message["content"].strip()),
                    reasoning_present=isinstance(message.get("reasoning"), str) and bool(message["reasoning"].strip()),
                    tool_call_count=len(message["tool_calls"]) if isinstance(message.get("tool_calls"), list) else 0)
                finish = response["choices"][0].get("finish_reason")
                if finish in {"stop", "length", "tool_calls", "function_call", "content_filter"}:
                    self.last_diagnostics["finish_reason"] = finish
                usage = response.get("usage")
                if isinstance(usage, dict):
                    self.last_diagnostics["usage"] = {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                                                       if type(usage.get(k)) is int and 0 <= usage[k] <= 10**9}
                return message
            except (ModelHTTPError, error.HTTPError) as exception:
                diagnostic = exception if isinstance(exception, ModelHTTPError) else _safe_http_error(exception, read_body=False)
                retry = diagnostic.status in {429, 500, 502, 503, 504}
                self.last_diagnostics["http_status"] = diagnostic.status
                # Only safe categories/codes enter traces, even for injected errors.
                for name, value in (("provider_code", _error_code(diagnostic.provider_code)),
                                    ("provider_type", diagnostic.provider_type if isinstance(diagnostic.provider_type, str) and diagnostic.provider_type in ERROR_CODES else None),
                                    ("parameter", diagnostic.parameter if isinstance(diagnostic.parameter, str) and diagnostic.parameter in REQUEST_FIELDS else None)):
                    if value is not None:
                        self.last_diagnostics[name] = value
                if not retry or attempt == self.config.retries:
                    raise diagnostic from None
                delay = diagnostic.retry_after
                if delay is None:
                    delay = (2 * (2**attempt) + random.uniform(0, 0.25)) if diagnostic.status == 429 else 0.25 * (2**attempt)
            except DeadlineExceeded:
                raise
            except ModelError:
                raise
            except (error.URLError, TimeoutError, OSError):
                if attempt == self.config.retries:
                    raise ModelError("The model endpoint could not be reached within its timeout.") from None
            except (ValueError, KeyError, IndexError, TypeError):
                raise ModelError("The model endpoint returned an invalid response.") from None
            if delay + min(1, self.config.timeout) >= remaining(deadline):
                raise ModelError("Provider cooldown or retry delay cannot fit within the execution deadline.")
            self.last_diagnostics["retry_delay_seconds"] = delay
            time.sleep(delay)
        raise ModelError("The model request failed.")
