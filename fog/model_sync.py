"""Download, validate and atomically activate versioned fingerprints."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from shared.ips_core import Fingerprint, load_fingerprint


@dataclass(frozen=True, slots=True)
class SyncResult:
    updated: bool
    version: str | None
    error: str | None = None


def _as_url(value: str | Path) -> str:
    text = str(value)
    if "://" in text:
        return text
    return Path(text).expanduser().resolve().as_uri()


def _utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class ModelSync:
    """Keep the fog aligned with the latest published fingerprint."""

    def __init__(
        self,
        cache_dir: str | Path,
        latest_url: str | Path,
        *,
        token: str | None = None,
        timeout: float = 10.0,
        max_bytes: int = 5_000_000,
        fetch: Callable[[str], bytes] | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir).expanduser()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.latest_url = _as_url(latest_url)
        self.token = token
        self.timeout = float(timeout)
        self.max_bytes = int(max_bytes)
        self._fetch = fetch or self._fetch_bytes
        self._lock = threading.RLock()
        self._current: Fingerprint | None = None
        self._synced_at: str | None = None
        self._last_error: str | None = None
        self.active_csv = self.cache_dir / "active.csv"
        self.active_meta = self.cache_dir / "active.json"

    def current(self) -> Fingerprint | None:
        with self._lock:
            return self._current

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "version": self._current.version if self._current else None,
                "model": self._current.model if self._current else None,
                "source": self._current.source if self._current else None,
                "synced_at": self._synced_at,
                "last_error": self._last_error,
            }

    def load_active(
        self,
        fallback_path: str | Path,
        *,
        fallback_version: str = "v1",
        fallback_model: str = "knn-v1",
    ) -> Fingerprint:
        with self._lock:
            if self.active_meta.is_file() and self.active_csv.is_file():
                try:
                    meta = json.loads(self.active_meta.read_text(encoding="utf-8"))
                    fingerprint = replace(
                        load_fingerprint(
                            self.active_csv,
                            version=str(meta["version"]),
                            model=str(meta.get("model", fallback_model)),
                        ),
                        source=meta.get("source", str(self.active_csv)),
                    )
                    self._current = fingerprint
                    self._synced_at = meta.get("synced_at")
                    self._last_error = None
                    return fingerprint
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    self._last_error = f"active fingerprint invalid: {exc}"

            fingerprint = load_fingerprint(
                fallback_path,
                version=fallback_version,
                model=fallback_model,
            )
            self._current = fingerprint
            return fingerprint

    def sync(self) -> SyncResult:
        try:
            latest_bytes = self._fetch(self.latest_url)
            latest = json.loads(latest_bytes.decode("utf-8"))
            if not isinstance(latest, dict):
                raise ValueError("latest.json must be an object")

            version = latest.get("version")
            model = latest.get("model", "knn-v1")
            if not isinstance(version, str) or not version.strip():
                raise ValueError("latest.json is missing a valid version")
            if not isinstance(model, str) or not model.strip():
                raise ValueError("latest.json is missing a valid model")

            with self._lock:
                if (
                    self._current is not None
                    and self._current.version == version
                    and self._current.model == model
                ):
                    self._last_error = None
                    return SyncResult(updated=False, version=version)

            csv_url = self._resolve_csv_url(latest)
            csv_bytes = self._fetch(csv_url)
            self._install(
                csv_bytes,
                version=version,
                model=model,
                source=csv_url,
            )
            return SyncResult(updated=True, version=version)
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            with self._lock:
                self._last_error = message
            return SyncResult(updated=False, version=None, error=message)

    def _resolve_csv_url(self, latest: dict[str, Any]) -> str:
        csv_url = latest.get("csv_url")
        if isinstance(csv_url, str) and csv_url.strip():
            return urllib.parse.urljoin(self.latest_url, csv_url.strip())

        key = latest.get("key")
        if not isinstance(key, str) or not key.strip():
            raise ValueError("latest.json must include key or csv_url")
        key = key.strip()
        if "://" in key:
            return key
        return urllib.parse.urljoin(self.latest_url, "../" + key.lstrip("/"))

    def _install(
        self,
        csv_bytes: bytes,
        *,
        version: str,
        model: str,
        source: str,
    ) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix="fingerprint-",
            suffix=".csv",
            dir=str(self.cache_dir),
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(csv_bytes)
            fingerprint = replace(
                load_fingerprint(temp_path, version=version, model=model),
                source=source,
            )
            os.replace(temp_path, self.active_csv)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

        meta = {
            "version": version,
            "model": model,
            "source": source,
            "sha256": hashlib.sha256(csv_bytes).hexdigest(),
            "synced_at": _utc_now_iso(),
        }
        self._write_json_atomic(self.active_meta, meta)
        with self._lock:
            self._current = fingerprint
            self._synced_at = meta["synced_at"]
            self._last_error = None

    def _write_json_atomic(self, path: Path, value: dict[str, Any]) -> None:
        fd, temp_name = tempfile.mkstemp(
            prefix="active-",
            suffix=".json",
            dir=str(self.cache_dir),
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    def _fetch_bytes(self, url: str) -> bytes:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "iot-wifi-ips-fog/1.0"},
        )
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            data = response.read(self.max_bytes + 1)
        if len(data) > self.max_bytes:
            raise ValueError("download exceeds the maximum allowed size")
        return data
