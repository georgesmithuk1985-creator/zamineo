"""Keys live only in the Windows Credential Manager. They are never written to a file, a log or an error text."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading

SERVICE, OLD_SERVICE = "Zamineo", "PrintivoAIStudio"          # the second one: keys saved before version 1.2, still read
if os.environ.get("PRINTIVO_HOME"):   # tests and portable copies never see or change the keys of the installed program
    SERVICE += "-" + hashlib.sha1(os.environ["PRINTIVO_HOME"].lower().encode()).hexdigest()[:8]
    OLD_SERVICE = ""
# (module, class) of backends that encrypt with the user's login. Plain-text or "null" backends are refused.
SECURE_BACKENDS = {("keyring.backends.Windows", "WinVaultKeyring"), ("keyring.backends.macOS", "Keyring"),
                   ("keyring.backends.SecretService", "Keyring"), ("keyring.backends.kwallet", "DBusKeyring")}
MAX_LENGTH = 1200                     # one Windows credential holds 2560 bytes of UTF-16
HIDDEN = "[hidden]"

_known: set[str] = set()
_lock = threading.Lock()
_PATTERNS = (
    re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?)(?:(?:key|bearer|basic|token)\s+)?[^\s'\",}\]]+"),
    re.compile(r"(?i)(x-goog-api-key['\"]?\s*[:=]\s*['\"]?)[^\s'\",}\]]+"),
    re.compile(r"(?i)(\b(?:bearer|key)\s+)[A-Za-z0-9._~+/=:-]{16,}"),
    re.compile(r"(?i)([?&](?:key|api_key|token|identity|signature|x-amz-signature)=)[^&\s'\"]+"),
    re.compile(r"()\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}:[0-9a-fA-F]{16,}\b"),      # fal key
    re.compile(r"()\bAIza[0-9A-Za-z_-]{20,}"),                                                       # Google key
)


class CredentialError(Exception):
    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key, self.params = key, params


def remember_secret(value: str | None) -> None:
    if value and len(value) >= 6:
        with _lock:
            _known.add(value)


def redact(text: str) -> str:
    with _lock:
        known = sorted(_known, key=len, reverse=True)
    for secret in known:
        text = text.replace(secret, HIDDEN)
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: m.group(1) + HIDDEN, text)
    return text


class RedactingFilter(logging.Filter):
    """Removes keys and Authorization headers from a log record, also from its traceback."""

    def filter(self, record: logging.LogRecord) -> bool:
        clean_record(record)
        return True


def clean_record(record: logging.LogRecord) -> logging.LogRecord:
    try:
        message = record.getMessage()
    except Exception:                                       # broken format arguments
        message = str(record.msg)
    record.msg, record.args = redact(message), ()
    if record.exc_info and record.exc_info[0] is not None:
        record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
        record.exc_info = None
    if record.stack_info:
        record.stack_info = redact(record.stack_info)
    return record


def install_redaction() -> None:
    """Clean every log record of the whole process at birth, whatever logger or handler is used. Safe to call twice."""
    current = logging.getLogRecordFactory()
    if getattr(current, "printivo_redacts", False):
        return

    def factory(*args, **kwargs):
        return clean_record(current(*args, **kwargs))

    factory.printivo_redacts = True
    logging.setLogRecordFactory(factory)


def mask(value: str | None) -> str:
    """Last four characters, and nothing at all of a short value."""
    if not value:
        return ""
    return "••••" + (value[-4:] if len(value) >= 12 else "")


def _default_backend():
    import sys
    if sys.platform == "win32":                 # named directly: entry points are not found inside a PyInstaller exe
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    import keyring
    return keyring.get_keyring()


def is_secure(backend) -> bool:
    return (type(backend).__module__, type(backend).__name__) in SECURE_BACKENDS


class Credentials:
    def __init__(self, backend=None, service: str = SERVICE, old_service: str | None = None):
        try:
            backend = backend or _default_backend()
        except Exception as exc:
            raise CredentialError("err_no_secure_storage") from exc
        if not is_secure(backend):
            raise CredentialError("err_no_secure_storage")
        self._backend, self._service = backend, service
        self._old = old_service if old_service is not None else OLD_SERVICE if service == SERVICE else ""

    def _do(self, call):
        try:
            return call()
        except Exception as exc:                # the text of a keyring error could contain the value
            raise CredentialError("err_key_storage", reason=type(exc).__name__) from None

    def save(self, provider: str, value: str) -> None:
        value = "".join(value.split())          # keys never contain spaces; pasted text often does
        if not value or not value.isascii() or not value.isprintable() or len(value) > MAX_LENGTH:
            raise CredentialError("err_key_format")
        remember_secret(value)
        self._do(lambda: self._backend.set_password(self._service, provider, value))
        if self.get(provider) != value:
            raise CredentialError("err_key_storage", reason="verify")

    def get(self, provider: str) -> str | None:
        value = self._do(lambda: self._backend.get_password(self._service, provider))
        if not value and self._old:
            value = self._do(lambda: self._backend.get_password(self._old, provider))
        remember_secret(value)
        return value or None

    def remove(self, provider: str) -> None:
        for service in filter(None, (self._service, self._old)):
            if self._do(lambda: self._backend.get_password(service, provider)) is not None:
                self._do(lambda: self._backend.delete_password(service, provider))

    def has(self, provider: str) -> bool:
        return self.get(provider) is not None

    def masked(self, provider: str) -> str:
        return mask(self.get(provider))
