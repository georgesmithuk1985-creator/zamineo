"""One small HTTP client for all services: HTTPS only, keys only to known hosts, no redirects, errors without secrets."""
from __future__ import annotations

import ipaddress
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import NameResolutionError, NewConnectionError

from .base import CloudCancelled, ProviderError
from .credentials import redact

TIMEOUT = (10, 60)
CHUNK = 1 << 20
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


def is_local(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_url(url: str, hosts: tuple[str, ...] = ()) -> str:
    """HTTPS is a must, except for this PC itself. With `hosts`, only these hosts (".x.y" = any host below x.y)."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.username or parts.password or not host or parts.scheme not in ("http", "https"):
        raise ProviderError("err_bad_url", url=redact(url)[:200])
    if parts.scheme != "https" and not is_local(host):
        raise ProviderError("err_https_needed")
    if hosts and not any(host == h or (h.startswith(".") and host.endswith(h)) for h in hosts):
        raise ProviderError("err_unexpected_host", f"host {host} is not on the list", host=host)
    return url


class _NoNetrc(requests.auth.AuthBase):
    """Without this, requests would replace our Authorization header with an entry of a .netrc file."""

    def __call__(self, request):
        return request


def _was_sent(exc: requests.RequestException) -> bool:
    if isinstance(exc, (requests.ConnectTimeout, requests.exceptions.ProxyError)):
        return False
    if isinstance(exc, requests.exceptions.SSLError):      # refused during the handshake = before our data was sent
        return not any(word in str(exc).lower() for word in ("certificate", "handshake", "wrong_version", "wrong version"))
    text_chain, seen = exc, set()
    while text_chain is not None and id(text_chain) not in seen:
        seen.add(id(text_chain))
        reason = getattr(text_chain, "reason", None) or (text_chain.args[0] if text_chain.args else None)
        if isinstance(reason, (NewConnectionError, NameResolutionError)):
            return False
        text_chain = reason if isinstance(reason, BaseException) else None
    return True


class Http:
    def __init__(self, hosts: tuple[str, ...] = (), session: requests.Session | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.hosts, self.session, self._sleep = hosts, session or requests.Session(), sleep

    def call(self, method: str, url: str, *, ok: tuple[int, ...] = (200,), retries: int = 0, timeout=TIMEOUT,
             any_host: bool = False, stream: bool = False, **kwargs) -> requests.Response:
        """`retries` only for calls that are safe to repeat. A paid call must leave it at 0."""
        check_url(url, () if any_host else self.hosts)
        for attempt in range(retries + 1):
            last = attempt == retries
            try:
                response = self.session.request(method, url, timeout=timeout, allow_redirects=False, stream=stream,
                                                auth=_NoNetrc(), **kwargs)
            except requests.RequestException as exc:
                if last:
                    sent = "maybe" if _was_sent(exc) else "no"
                    raise ProviderError("err_no_connection", redact(f"{type(exc).__name__}: {exc}")[:400],
                                        sent=sent) from None
            else:
                if response.status_code in ok:
                    return response
                if last or response.status_code not in RETRY_STATUS:
                    raise http_error(response)
                response.close()
            self._sleep(min(30.0, 1.5 * 2 ** attempt))
        raise AssertionError("unreachable")

    def json(self, method: str, url: str, **kwargs):
        return parse_json(self.call(method, url, **kwargs))

    def download(self, url: str, target: Path, headers: dict | None = None, expected: int | None = None,
                 progress=lambda done, total: None, cancelled=lambda: False, retries: int = 4,
                 any_host: bool = False) -> Path:
        """Continues a broken download where it stopped. The finished file appears under its name only when complete."""
        part = target.with_name(target.name + ".part")
        for attempt in range(retries + 1):
            have = part.stat().st_size if part.exists() else 0
            head = {**(headers or {}), "Accept-Encoding": "identity"}
            if have:
                head["Range"] = f"bytes={have}-"
            try:
                with self.call("GET", url, headers=head, ok=(200, 206, 416), stream=True, any_host=any_host) as r:
                    if r.status_code == 416:            # the part file does not fit the remote file
                        part.unlink()
                        continue
                    if r.status_code == 200:
                        have = 0
                    length = r.headers.get("Content-Length")
                    total = expected or (have + int(length) if length else 0)
                    with open(part, "ab" if have else "wb") as f:
                        for block in r.iter_content(CHUNK):
                            if cancelled():
                                raise CloudCancelled
                            f.write(block)
                            have += len(block)
                            progress(have, total)
                if total and have != total:
                    raise ProviderError("err_download_incomplete", f"{have} of {total} bytes")
                part.replace(target)
                return target
            except (requests.RequestException, ProviderError) as exc:
                if isinstance(exc, ProviderError) and exc.status and exc.status not in RETRY_STATUS:
                    raise
                if attempt == retries:
                    raise exc if isinstance(exc, ProviderError) else ProviderError(
                        "err_no_connection", redact(str(exc))[:300]) from None
            self._sleep(min(30.0, 1.5 * 2 ** attempt))
        raise ProviderError("err_download_incomplete", "too many attempts")


def parse_json(response: requests.Response):
    try:
        return response.json()
    except ValueError:
        raise ProviderError("err_bad_answer", redact(response.text)[:200], sent="maybe",
                            status=response.status_code) from None


def error_text(response: requests.Response) -> str:
    """The service's own words: fal {"detail":..}, fal platform and Google {"error":{"message":..}}."""
    try:
        data = response.json()
    except ValueError:
        return redact(response.text)[:300]
    if isinstance(data, list) and data:                # Google's interactions endpoint wraps errors in a list
        data = data[0]
    if isinstance(data, dict):
        inner = data.get("error") if isinstance(data.get("error"), dict) else data
        text = inner.get("message") or inner.get("detail") or data
        if isinstance(text, list):
            text = "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in text)
        return redact(str(text))[:300]
    return redact(str(data))[:300]


def http_error(response: requests.Response) -> ProviderError:
    code, detail = response.status_code, error_text(response)
    bad_key = code == 401 or (code == 400 and "api key not valid" in detail.lower())
    key = ("err_key_invalid" if bad_key else "err_no_credit" if code == 402 else "err_key_forbidden" if code == 403
           else "err_not_found_remote" if code == 404 else "err_too_many_requests" if code == 429
           else "err_service_down" if code >= 500 else "err_service_refused")
    # 4xx means refused. After a 5xx we cannot know whether the service kept the request.
    return ProviderError(key, f"HTTP {code}: {detail}", sent="rejected" if code < 500 else "maybe", status=code,
                         reason=detail)
