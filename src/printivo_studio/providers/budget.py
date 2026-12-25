"""Money rules. The only place that can allow a paid request or an upload.

States of a ledger row:
  quoted     a price was shown; nothing is reserved
  approved   the user agreed to the upload and to the cost; the amount is reserved; nothing was submitted yet
  unknown    the request was on its way and no answer is stored (crash, lost connection). Counted as spent,
             never sent again automatically
  submitted  accepted by the service, which gave a request id. Continued by that id, never sent again
  finished   the result is on this PC
  failed     refused, failed or cancelled without a charge

Protection against paying twice: the change approved -> unknown is one atomic database step that only one caller can
win, and a unique index allows one approved/submitted/unknown row per project + engine + range + source.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time

from ..core.store import Store
from .base import CloudJob, ProviderError, Quote, usd

QUOTE_LIFETIME = 30 * 60
APPROVAL_LIFETIME = 24 * 3600                # an approved job that was never sent needs a new approval after this time
ACTIVE = ("approved", "submitted", "unknown")
LIMIT_KEY = "budget_limit_usd"
_SEAL = object()


class ApprovalToken:
    """Proof that the user agreed to exactly one job. Only BudgetManager can make one."""
    __slots__ = ("_budget", "_nonce", "usage_id", "provider")

    def __init__(self, budget: "BudgetManager", usage_id: int, provider: str, nonce: str, seal: object = None):
        if seal is not _SEAL:
            raise TypeError("An ApprovalToken can only come from the budget module.")
        self._budget, self.usage_id, self.provider, self._nonce = budget, usage_id, provider, nonce

    @property
    def value(self) -> str:
        """Text form for the worker process. It is worth one job only."""
        return f"{self.usage_id}.{self._nonce}"

    def __repr__(self) -> str:
        return f"<ApprovalToken {self.usage_id}>"

    @property
    def row(self) -> dict:
        return self._budget.store.get_usage(self.usage_id)

    def require(self, provider: str, action: str) -> dict:
        """Raises unless this approval covers `action` ("upload", "submit" or "resume") for this provider, now."""
        row = self._budget._checked_row(self.usage_id, self._nonce)
        consent = row["detail"].get("consent", {})
        wanted = ("submitted",) if action == "resume" else ("approved",)
        if (self.provider != provider or row["provider"] != provider or row["state"] not in wanted
                or not consent.get("upload") or not consent.get("cost")):
            raise ProviderError("err_not_approved", f"usage {self.usage_id} is {row['state']}, wanted {action}")
        if action != "resume":
            self._budget._check_limit(row)
        return row

    # --- state changes used by the providers ---
    def begin_submit(self) -> None:
        request = {**self.row["request"], "sent_at": time.time()}
        if not self._budget.store.update_usage(self.usage_id, expect_state="approved", state="unknown", request=request):
            raise ProviderError("err_already_sent", f"usage {self.usage_id}")

    def not_sent(self) -> None:
        self._budget.store.update_usage(self.usage_id, expect_state="unknown", state="approved")

    def submitted(self, job: CloudJob) -> None:
        self._budget.store.update_usage(self.usage_id, state="submitted", request_id=job.request_id, error=None)
        self.remember(job=job.data)

    def remember(self, **values) -> None:
        self._budget._merge(self.usage_id, "request", values)

    def failed(self, error: str, actual_usd: float | None = None) -> None:
        self._budget.store.update_usage(self.usage_id, state="failed", error=error, actual_usd=actual_usd)

    def finished(self, actual_usd: float | None = None, estimate_usd: float | None = None,
                 cost_note: str | None = None, **detail) -> None:
        fields = {"state": "finished", "actual_usd": actual_usd, "error": None}
        if estimate_usd is not None:
            fields["estimate_usd"] = estimate_usd
        fields["cost_note"] = "reported" if actual_usd is not None else cost_note or "estimate"
        self._budget.store.update_usage(self.usage_id, **fields)
        if detail:
            self._budget._merge(self.usage_id, "detail", detail)


class BudgetManager:
    def __init__(self, store: Store):
        self.store = store

    # --- the monthly limit -----------------------------------------------------------------------------------------
    @property
    def limit(self) -> float:
        return float(self.store.get_setting(LIMIT_KEY, 0.0))

    def set_limit(self, usd: float) -> float:
        usd = float(usd)
        if not 0 <= usd <= 100000:                      # also refuses nan
            raise ProviderError("err_budget_value")
        self.store.set_setting(LIMIT_KEY, round(usd, 2))
        return self.limit

    def summary(self) -> dict:
        """USD of the current month. An unknown request counts as spent until it is cleared up."""
        spent = reserved = 0.0
        for row in self.store.list_usage(month=time.strftime("%Y-%m"), limit=100000):
            if not row["paid"]:
                continue
            if row["state"] == "approved":
                reserved += row["estimate_usd"] or 0.0
            elif row["state"] in ("submitted", "finished", "unknown"):
                spent += row["actual_usd"] if row["actual_usd"] is not None else row["estimate_usd"] or 0.0
            elif row["state"] == "failed":
                spent += row["actual_usd"] or 0.0
        return {"limit": self.limit, "spent": spent, "reserved": reserved,
                "remaining": max(0.0, self.limit - spent - reserved)}

    def fits(self, usd: float | None) -> bool:
        return (usd or 0.0) <= self.summary()["remaining"] + 1e-9

    def _check_limit(self, row: dict) -> None:
        """The limit may have been lowered after the approval."""
        if row["paid"]:
            s = self.summary()                           # this row is already part of `reserved`
            if s["spent"] + s["reserved"] > s["limit"] + 1e-9:
                raise ProviderError("err_over_budget", limit=usd(s["limit"]), needed=usd(row["estimate_usd"]))

    # --- quote -> approval -----------------------------------------------------------------------------------------
    def add_quote(self, quote: Quote, kind: str, project: str | None, idem_key: str, paid: bool,
                  request: dict) -> str:
        """Writes the quote down and returns the token text for the approval dialog."""
        if paid and quote.estimate_usd is None:
            raise ProviderError("err_price_unknown")
        self.store.drop_old_quotes(24 * 3600)
        for old in self.store.list_usage(states=("approved",)):
            if not _fresh(old):
                self.release(old["id"], "expired")
        nonce = secrets.token_urlsafe(24)
        row = self.store.add_usage(
            provider=quote.provider, engine=quote.engine, kind=kind, project=project, idem_key=idem_key,
            state="quoted", paid=paid, estimate_usd=quote.estimate_usd, token_hash=_hash(nonce), request=request,
            detail={"unit": [quote.unit_key, quote.unit_params], "live_price": quote.live_price})
        return f"{row['id']}.{nonce}"

    def active(self, idem_key: str) -> dict | None:
        rows = self.store.list_usage(states=ACTIVE, idem_key=idem_key)
        return rows[0] if rows else None

    def already_finished(self, idem_key: str) -> bool:
        return bool(self.store.list_usage(states=("finished",), idem_key=idem_key, limit=1))

    def approve(self, token: str, consent_upload: bool, consent_cost: bool) -> ApprovalToken:
        """Both consents must be real True values given for this quote."""
        usage_id, nonce = _split(token)
        with self.store.transaction():
            row = self._checked_row(usage_id, nonce)
            if row["state"] != "quoted":
                raise ProviderError("err_already_approved")
            if consent_upload is not True or consent_cost is not True:
                raise ProviderError("err_consent_missing")
            if time.time() - row["created"] > QUOTE_LIFETIME:
                raise ProviderError("err_quote_expired")
            other = self.active(row["idem_key"])
            if other is not None:
                if other["state"] != "approved":
                    raise ProviderError("err_already_running", f"usage {other['id']} is {other['state']}")
                # Approved earlier but never submitted (closed during the upload). Its token becomes worthless.
                self.store.update_usage(other["id"], state="failed", error="replaced", actual_usd=0.0)
            if row["paid"]:
                if self.limit <= 0:
                    raise ProviderError("err_no_budget")
                if not self.fits(row["estimate_usd"]):
                    raise ProviderError("err_over_budget", limit=usd(self.limit), needed=usd(row["estimate_usd"]))
            detail = {**row["detail"], "consent": {"upload": True, "cost": True, "time": time.time()}}
            try:
                self.store.update_usage(usage_id, expect_state="quoted", state="approved", detail=detail,
                                        month=time.strftime("%Y-%m"))
            except sqlite3.IntegrityError as exc:
                raise ProviderError("err_already_running") from exc
        return ApprovalToken(self, usage_id, row["provider"], nonce, _SEAL)

    def decline(self, token: str) -> None:
        usage_id, nonce = _split(token)
        self._checked_row(usage_id, nonce)
        self.store.delete_quote(usage_id)

    def load(self, token: str) -> ApprovalToken:
        """The approval from its text form (worker process)."""
        usage_id, nonce = _split(token)
        row = self._checked_row(usage_id, nonce)
        if row["state"] not in ACTIVE:
            raise ProviderError("err_not_approved", f"usage {usage_id} is {row['state']}")
        return ApprovalToken(self, usage_id, row["provider"], nonce, _SEAL)

    def reopen(self, usage_id: int) -> ApprovalToken:
        """A new token for a job the user has already approved, to continue it after a restart. It cannot cause a second
        charge: a row that was sent can only be resumed, and a row that was not sent can still be sent once."""
        row = self.store.get_usage(usage_id)
        if row["state"] not in ACTIVE or not row["detail"].get("consent"):
            raise ProviderError("err_not_approved", f"usage {usage_id} is {row['state']}")
        if row["state"] == "approved" and not _fresh(row):
            self.release(usage_id, "expired")
            raise ProviderError("err_quote_expired")
        nonce = secrets.token_urlsafe(24)
        self.store.update_usage(usage_id, token_hash=_hash(nonce))
        return ApprovalToken(self, usage_id, row["provider"], nonce, _SEAL)

    def release(self, usage_id: int, why: str) -> None:
        """Give the reserved amount of an approved job back. Does nothing once the job was sent."""
        self.store.update_usage(usage_id, expect_state="approved", state="failed", error=why, actual_usd=0.0)

    def pending(self) -> list[dict]:
        """Jobs that were sent and whose result is not here yet."""
        return self.store.list_usage(states=("submitted", "unknown"))

    def clear_unknown(self, usage_id: int, charged: bool) -> None:
        """The user looked at the service's own page and tells whether the request was charged."""
        if charged:
            ok = self.store.update_usage(usage_id, expect_state="unknown", state="finished", cost_note="user")
        else:
            ok = self.store.update_usage(usage_id, expect_state="unknown", state="failed", error="not_charged")
        if not ok:
            raise ProviderError("err_not_found_remote")

    # --- internal --------------------------------------------------------------------------------------------------
    def _checked_row(self, usage_id: int, nonce: str) -> dict:
        row = self.store.get_usage(usage_id)
        if not hmac.compare_digest(row["token_hash"] or "", _hash(nonce)):
            raise ProviderError("err_not_approved", "token does not match")
        return row

    def _merge(self, usage_id: int, column: str, values: dict) -> None:
        with self.store.transaction():
            row = self.store.get_usage(usage_id)
            self.store.update_usage(usage_id, **{column: {**row[column], **values}})


def _fresh(row: dict) -> bool:
    return time.time() - row["detail"].get("consent", {}).get("time", 0) < APPROVAL_LIFETIME


def _hash(nonce: str) -> str:
    return hashlib.sha256(nonce.encode()).hexdigest()


def _split(token: str) -> tuple[int, str]:
    number, _, nonce = str(token).partition(".")
    if not number.isdigit() or not nonce:
        raise ProviderError("err_not_approved", "malformed token")
    return int(number), nonce
