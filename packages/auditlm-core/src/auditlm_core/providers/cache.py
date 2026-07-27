"""Deterministic-replay response cache for model-provider calls (blueprint §9.9, Phase 2 §5a).

Backend is a single local JSON file — no Redis/DB, matching Phase 1's "local, no infrastructure"
posture. Per ADR 0006/0008, entries never carry the raw prompt or raw response free text by
default (only the parsed structured verdict + usage bookkeeping); the prompt only ever appears
hashed into the cache key, never stored. Pass ``content_capture=True`` to opt into storing the
raw response text as well, for local debugging only.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import orjson

from auditlm_core.schemas.provider import ModelResponse


class ResponseCache:
    def __init__(self, path: str | Path, *, content_capture: bool = False) -> None:
        self.path = Path(path)
        self.content_capture = content_capture

    @staticmethod
    def make_key(
        *,
        provider: str,
        model: str,
        prompt: str,
        rubric_version: str,
        temperature: float,
        sample_index: int,
    ) -> str:
        payload = "|".join(
            [provider, model, prompt, rubric_version, f"{temperature:.4f}", str(sample_index)]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {}
        try:
            return dict(orjson.loads(self.path.read_bytes()))
        except orjson.JSONDecodeError:
            return {}

    def get(self, key: str) -> ModelResponse | None:
        entry = self._load().get(key)
        if entry is None:
            return None
        return ModelResponse.model_validate(entry)

    def put(self, key: str, response: ModelResponse) -> None:
        entries = self._load()
        payload = response.model_dump(mode="json")
        if not self.content_capture:
            payload["content"] = ""
        entries[key] = payload
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(entries, indent=2, sort_keys=True))


__all__ = ["ResponseCache"]
