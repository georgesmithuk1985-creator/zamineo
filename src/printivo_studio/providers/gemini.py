"""Google AI Studio: draws a studio background from the user's description. Never used for cutting people out.

Official pages used (read 2026-12-23):
  model, sizes, REST call  https://ai.google.dev/gemini-api/docs/image-generation
  model page               https://ai.google.dev/gemini-api/docs/models/gemini-nano-banana-3
  prices                   https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3
  answer format            https://ai.google.dev/api/interactions-api
  storage, store=false     https://ai.google.dev/gemini-api/docs/interactions-overview#data-storage-retention
  terms, data use          https://ai.google.dev/gemini-api/terms
  failed requests          https://ai.google.dev/gemini-api/docs/billing
  free key check           https://ai.google.dev/api/models  (GET /v1beta/models/{model})
  limits of that check     https://ai.google.dev/gemini-api/docs/troubleshooting
"""
from __future__ import annotations

import base64
from typing import Callable

from .base import PaidService, ProviderError, ProviderInfo, Quote, TestResult
from .web import Http

BASE = "https://generativelanguage.googleapis.com/v1beta"
MODEL = "gemini-nano-banana-3"
CHECKED = "2026-12-23"
IMAGE_USD = {"1K": 0.0336, "2K": 0.0504, "4K": 0.1134, "8K": 0.3402}         # tokens x $30 per million
PIXELS = {"1K": "1344x756", "2K": "2720x1530", "4K": "5440x3060", "8K": "10880x6120"}     # 16:9
IN_USD, TEXT_USD, IMAGE_TOKEN_USD = 1.50e-6, 7.50e-6, 30.0e-6
THINKING_ALLOWANCE = 3000                 # thinking is billed as text and its length is not known beforehand
MAX_PROMPT = 2000
RULES = ("Photorealistic empty video studio background plate for a presenter who will be placed in front of it later. "
         "Eye-level camera, straight horizon, soft even light, calm centre, no people, no hands, no text, no logos, "
         "no watermark. The room: ")


class GeminiImages(PaidService):
    info = ProviderInfo(
        key="google_ai_studio", name="Google AI Studio", purpose_key="purpose_background", price_key="price_gemini",
        price_params={"price": "0.11", "size": "4K"}, retention_key="retention_gemini", retention_params={},
        sent_key="sent_prompt", website="https://aistudio.google.com/apikey", destination="Google (Gemini API)",
        sources=("https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3",
                 "https://ai.google.dev/gemini-api/terms",
                 "https://ai.google.dev/gemini-api/docs/interactions-overview#data-storage-retention"),
        checked=CHECKED, kind="image", license_key="license_gemini")

    def __init__(self, get_key: Callable[[], str | None], base: str = BASE, http: Http | None = None,
                 hosts: tuple[str, ...] = ("generativelanguage.googleapis.com",)):
        self._get_key, self.base, self.http = get_key, base, http or Http(hosts)

    def _headers(self) -> dict:
        key = self._get_key()
        if not key:
            raise ProviderError("err_no_key")
        return {"x-goog-api-key": key}

    def test_connection(self) -> TestResult:
        """Reads the description of the model. Free. Google says it does not prove that billing is active."""
        try:
            self.http.json("GET", f"{self.base}/models/{MODEL}", headers=self._headers(), retries=1)
        except ProviderError as exc:
            return TestResult(False, "err_cloud_model_missing" if exc.key == "err_not_found_remote" else exc.key, exc.params)
        return TestResult(True, "test_ok_gemini")

    def quote(self, prompt: str, size: str = "4K") -> Quote:
        prompt = check_prompt(prompt)
        usd = IMAGE_USD[size] + len((RULES + prompt).encode()) * IN_USD + THINKING_ALLOWANCE * TEXT_USD
        return Quote(self.info.key, MODEL, round(usd, 4), "price_gemini", {"price": f"{IMAGE_USD[size]:.2f}", "size": size},
                     False, (("note_list_price", {"date": CHECKED}),))

    def generate(self, prompt: str, approval, size: str = "4K") -> tuple[bytes, str, float | None]:
        """(picture bytes, mime type, cost worked out from the token counts Google reports). One paid request."""
        prompt = check_prompt(prompt)
        head = {**self._headers(), "Api-Revision": "2026-05-20"}
        body = {"model": MODEL, "input": [{"type": "text", "text": RULES + prompt}], "store": False,
                "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "16:9",
                                    "image_size": size}}
        def send() -> dict:
            try:
                return self.http.json("POST", f"{self.base}/interactions", headers=head, json=body, timeout=(10, 300))
            except ProviderError as exc:
                if exc.status >= 500:                 # Google: requests that end with 4xx or 5xx are not billed
                    exc.sent = "rejected"
                raise

        data = self._paid_call(approval, send)
        cost = _cost(data.get("usage"))
        for step in data.get("steps", []):
            for block in step.get("content", []) if step.get("type") == "model_output" else []:
                if block.get("type") == "image" and block.get("data"):
                    return base64.b64decode(block["data"]), block.get("mime_type", "image/jpeg"), cost
        # HTTP 200 without a picture: per Google's billing page at most the input text is charged
        approval.finished(estimate_usd=cost if cost is not None else 0.0, cost_note="usage", picture=False)
        raise ProviderError("err_no_picture", f"status {data.get('status')}", sent="rejected")


def check_prompt(prompt: str) -> str:
    prompt = " ".join(prompt.split())
    if not prompt:
        raise ProviderError("err_empty_prompt")
    if len(prompt) > MAX_PROMPT:
        raise ProviderError("err_long_prompt", limit=MAX_PROMPT)
    return prompt


def _cost(usage: dict | None) -> float | None:
    if not isinstance(usage, dict):
        return None
    images = sum(m.get("tokens", 0) for m in usage.get("output_tokens_by_modality", []) if m.get("modality") == "image")
    text = max(0, usage.get("total_output_tokens", 0) - images) + usage.get("total_thought_tokens", 0)
    return round(usage.get("total_input_tokens", 0) * IN_USD + text * TEXT_USD + images * IMAGE_TOKEN_USD, 6)
