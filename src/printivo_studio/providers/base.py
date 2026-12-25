"""Contract for every cloud service that can cut out the presenter, and the values that travel between the modules."""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

Progress = Callable[[int, int], None]        # done, total (bytes or frames)
Cancelled = Callable[[], bool]


class ProviderError(Exception):
    """`key` + `params` select a text in messages.py. `detail` is for the log and is already free of secrets.

    sent tells the ledger what happened to a request that can cost money:
      "no"       it never reached the service      -> nothing to pay, may be tried again
      "rejected" the service refused it            -> nothing to pay
      "maybe"    no answer arrived                 -> unknown, never sent again automatically
    """

    def __init__(self, key: str, detail: str = "", sent: str = "no", status: int = 0, **params: Any):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail, self.sent, self.status, self.params = key, detail, sent, status, params


class CloudCancelled(Exception):
    """The user stopped the job."""


class CloudPaused(Exception):
    """The app is closing. The job stays as it is and continues at the next start."""


def usd(value: float | None) -> str:
    if value is None:
        return ""
    return f"${value:,.2f}" if value >= 0.1 or value == 0 else f"${value:.4f}".rstrip("0")


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str                                   # brand name, the same in both languages
    purpose_key: str
    price_key: str
    price_params: dict
    retention_key: str
    retention_params: dict
    sent_key: str                               # what exactly leaves this PC
    website: str                                # where the user gets the key
    destination: str
    sources: tuple[str, ...]                    # official pages the texts and prices come from
    checked: str                                # date the sources were read
    kind: str = "matting"                       # "matting" | "image"
    license_key: str = "license_cloud"
    needs_url: bool = False
    paid: bool = True
    temporal: bool | None = None                # None: the service does not say
    max_seconds: float | None = None
    max_side: int | None = None


@dataclass(frozen=True)
class TestResult:
    ok: bool
    key: str
    params: dict = field(default_factory=dict)

    @property
    def status(self) -> str:
        return "ok" if self.ok else "error"


@dataclass(frozen=True)
class VideoRequest:
    """One piece of a source video, on the constant frame grid of media.video_io.read_frames."""
    project: str
    source: str
    first_frame: int
    frames: int
    width: int                                  # size of the picture that is sent and of the matte that comes back
    height: int
    fps: str                                    # exact fraction, e.g. "30000/1001"
    fingerprint: str
    options: dict = field(default_factory=dict)

    @property
    def seconds(self) -> float:
        return float(self.frames / Fraction(self.fps))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "VideoRequest":
        return cls(**data)


@dataclass(frozen=True)
class Quote:
    provider: str
    engine: str
    estimate_usd: float | None                  # None: the app cannot know it (a server the user rents himself)
    unit_key: str
    unit_params: dict
    live_price: bool = False                    # True: the unit price was read from the service just now
    notes: tuple[tuple[str, dict], ...] = ()


@dataclass
class CloudJob:
    provider: str
    request_id: str
    data: dict = field(default_factory=dict)    # what is needed to continue after a restart, never a key


@dataclass(frozen=True)
class JobStatus:
    state: str                                  # "queued" | "running" | "done" | "failed" | "cancelled"
    done: int | None = None                     # None: the service does not report progress
    total: int | None = None
    fps: float | None = None
    queue_position: int | None = None
    error_key: str = ""
    error_detail: str = ""


@dataclass
class CloudResult:
    segments: list[dict]                        # {"file","first_frame","frames"}
    width: int
    height: int
    frames: int
    native_width: int                           # size the service really delivered
    native_height: int
    actual_usd: float | None = None             # only when the service itself reports the amount
    notes: list[dict] = field(default_factory=list)


def source_fingerprint(path: str | Path) -> str:
    """Identifies the source without reading a multi-gigabyte file completely."""
    path = Path(path)
    stat = path.stat()
    digest = hashlib.sha256(f"{stat.st_size}:{stat.st_mtime_ns}".encode())
    with open(path, "rb") as f:
        digest.update(f.read(1 << 20))
        if stat.st_size > 1 << 21:
            f.seek(-(1 << 20), 2)
            digest.update(f.read())
    return digest.hexdigest()


def idempotency_key(project: str, engine: str, what: str, fingerprint: str) -> str:
    return hashlib.sha256("\x1f".join((project or "", engine, what, fingerprint)).encode()).hexdigest()


class PaidService(ABC):
    """Shared by video and picture services: every request that can cost money or send data needs an ApprovalToken."""
    info: ProviderInfo

    @abstractmethod
    def test_connection(self) -> TestResult:
        """Checks the key with a call that costs nothing."""

    def _require(self, approval, action: str) -> None:
        from .budget import ApprovalToken
        if not isinstance(approval, ApprovalToken):
            raise ProviderError("err_not_approved", "no approval token")
        approval.require(self.info.key, action)

    def _paid_call(self, approval, call: Callable[[], Any]) -> Any:
        """Writes the intention down first, then sends. A crash between the two leaves state 'unknown', and an
        'unknown' request is never sent a second time."""
        self._require(approval, "submit")
        approval.begin_submit()
        try:
            return call()
        except ProviderError as exc:
            if exc.sent == "no":
                approval.not_sent()
            elif exc.sent == "rejected":
                approval.failed(exc.key)
            raise


class CloudMattingProvider(PaidService):
    @abstractmethod
    def quote(self, video: VideoRequest) -> Quote:
        """Price before anything is sent. Raises ProviderError when the service cannot take this piece."""

    @abstractmethod
    def upload(self, clip: Path, video: VideoRequest, approval, progress: Progress, cancelled: Cancelled) -> dict:
        """Send the prepared clip. Returns what submit() needs."""

    @abstractmethod
    def _send(self, remote: dict, video: VideoRequest) -> CloudJob:
        """The one request that starts the job. Called by submit() only."""

    def submit(self, remote: dict, video: VideoRequest, approval) -> CloudJob:
        """Start the job, once."""
        job = self._paid_call(approval, lambda: self._send(remote, video))
        approval.submitted(job)
        return job

    @abstractmethod
    def poll(self, job: CloudJob) -> JobStatus:
        ...

    @abstractmethod
    def download(self, job: CloudJob, video: VideoRequest, work: Path, out_dir: Path, segment_frames: int,
                 progress: Progress, check: Progress, cancelled: Cancelled) -> CloudResult:
        """Fetch the matte (progress in bytes) and store it as FFV1 gray segments (check in frames)."""

    @abstractmethod
    def cancel(self, job: CloudJob) -> str:
        """"removed" (nothing ran), "requested" (may still finish and cost money), "finished" or "missing"."""

    def check_price(self, remote: dict, approved_usd: float | None) -> None:
        """Last free price check for the uploaded clip. Raises when it would cost more than the user approved."""

    def discard_upload(self, remote: dict) -> bool:
        """Delete an upload that no job uses. False: the service did not confirm it."""
        return False

    def cleanup(self, job: CloudJob) -> bool:
        """Delete our files on the service after the download. False: not confirmed, they expire on their own."""
        return False

    def find_lost_job(self, remote: dict, since: float) -> CloudJob | None:
        """Look for a request whose answer we never received. None: the service answered and does not have it."""
        return None

    def actual_cost(self, job: CloudJob) -> float | None:
        """The charged amount, only when the service itself reports it."""
        return None
