"""Fog HTTP gateway: local prediction, SQLite history and cloud outbox."""

from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import parse_qs, urlparse

from shared.ips_core import (
    BSSID_REGEX,
    Fingerprint,
    KnnConfig,
    KnnModel,
    Prediction,
    aggregate_readings,
    canonical_json,
    load_fingerprint,
    normalize_bssid,
)

from .model_sync import ModelSync, SyncResult
from .outbox import Outbox


@dataclass(frozen=True, slots=True)
class FogConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    db_path: Path = Path("fog/fog.sqlite3")
    fingerprint_path: Path = Path("procesamiento/datos_entrada/fingerprint.csv")
    fingerprint_version: str = "v1"
    model: str = "knn-v1"
    window_seconds: float = 15.0
    min_aps: int = 2
    cloud_url: str | None = None
    cloud_token: str | None = None
    sync_url: str | None = None
    sync_token: str | None = None
    cache_dir: Path = Path("fog/cache")
    sync_interval: float = 300.0
    outbox_interval: float = 5.0
    request_timeout: float = 10.0
    max_pending: int = 2000

    def __post_init__(self) -> None:
        if not 0 < self.port < 65536:
            raise ValueError("port must be between 1 and 65535")
        if self.window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if isinstance(self.min_aps, bool) or self.min_aps < 1:
            raise ValueError("min_aps must be a positive integer")
        if self.sync_interval <= 0 or self.outbox_interval <= 0:
            raise ValueError("sync and outbox intervals must be positive")
        if self.max_pending < 1:
            raise ValueError("max_pending must be positive")


def _iso_z(value: datetime) -> str:
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class FogService:
    """Stateful fog logic independent from the HTTP server."""

    def __init__(
        self,
        config: FogConfig,
        fingerprint: Fingerprint,
        outbox: Outbox,
        *,
        model_sync: ModelSync | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config
        self._outbox = outbox
        self._model_sync = model_sync
        self._clock = clock
        self._wall_clock = wall_clock or (lambda: datetime.now().astimezone())
        self._lock = threading.RLock()
        self._fingerprint = fingerprint
        self._model = KnnModel(
            fingerprint,
            KnnConfig(min_aps=config.min_aps),
        )
        self._layout = self._build_layout(fingerprint)
        self._started_at = datetime.now(timezone.utc)
        self._counter = 0
        self._readings: dict[str, dict[str, tuple[float, float]]] = defaultdict(dict)
        self._pending: dict[str, list[tuple[str, float, int, float]]] = defaultdict(list)
        self._stats: dict[str, dict[str, Any]] = {}
        self._latest: dict[str, dict[str, Any]] = {}
        self._last_global: dict[str, Any] | None = None
        self._last_emit: dict[str, float] = {}
        self._session_ids: dict[str, str] = {}
        self._window_seq: dict[str, int] = defaultdict(int)
        self._init_db()

    def _init_db(self) -> None:
        path = Path(self.config.db_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(str(path), timeout=10)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS windows (
                    window_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    window_start TEXT NOT NULL,
                    window_end TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    fingerprint_version TEXT NOT NULL,
                    room TEXT,
                    point INTEGER,
                    zone TEXT,
                    confidence REAL,
                    aps INTEGER NOT NULL,
                    neighbors INTEGER NOT NULL,
                    readings_agg TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_windows_device_end "
                "ON windows(device_id, window_end DESC)"
            )

    @staticmethod
    def _build_layout(fingerprint: Fingerprint) -> dict[str, dict[str, list[int]]]:
        layout: dict[str, dict[str, list[int]]] = {}
        for reference in fingerprint.references:
            room = layout.setdefault(
                reference.room,
                {"interior": [], "pasillo": []},
            )
            lane = (
                "pasillo"
                if "pasillo" in reference.zone.lower() or reference.point >= 10
                else "interior"
            )
            if reference.point not in room[lane]:
                room[lane].append(reference.point)
        for segments in layout.values():
            for lane in segments:
                segments[lane].sort()
        return layout

    def _session_id(self, device: str) -> str:
        session = self._session_ids.get(device)
        if session is None:
            session = (
                f"session-{device}-"
                f"{self._started_at.strftime('%Y%m%dT%H%M%SZ')}"
            )
            self._session_ids[device] = session
        return session

    def process_reading(
        self,
        device_id: str,
        bssid: str,
        rssi: float,
        *,
        raw_bytes: int = 0,
    ) -> dict[str, Any]:
        device = str(device_id).strip()[:80]
        if not device:
            raise ValueError("device_id is required")
        normalized = normalize_bssid(bssid)
        try:
            value = float(rssi)
        except (TypeError, ValueError) as exc:
            raise ValueError("rssi must be a number") from exc
        if not math.isfinite(value) or not -120.0 <= value <= 0.0:
            raise ValueError("rssi must be finite and between -120 and 0")
        if isinstance(raw_bytes, bool) or not isinstance(raw_bytes, int) or raw_bytes < 0:
            raise ValueError("raw_bytes must be a non-negative integer")

        with self._lock:
            now = self._clock()
            wall = self._wall_clock()
            if wall.tzinfo is None:
                wall = wall.astimezone()

            self._counter += 1
            stats = self._stats.setdefault(
                device,
                {
                    "lecturas": 0,
                    "conocidas": 0,
                    "desconocidas": 0,
                    "ultima_lectura_iso": "",
                    "ultimo_bssid": "",
                    "bssid_reconocido": False,
                },
            )
            stats["lecturas"] += 1
            known = normalized in self._fingerprint.bssids
            stats["conocidas" if known else "desconocidas"] += 1
            stats["ultima_lectura_iso"] = wall.isoformat(timespec="seconds")
            stats["ultimo_bssid"] = normalized
            stats["bssid_reconocido"] = known

            if not known:
                return {
                    "estado": "recibido",
                    "usado": False,
                    "motivo": "BSSID fuera del fingerprint",
                    "dispositivo": device,
                }

            readings = self._readings[device]
            readings[normalized] = (value, now)
            for bssid_name, (_, stamp) in list(readings.items()):
                if now - stamp > self.config.window_seconds:
                    del readings[bssid_name]

            pending = self._pending[device]
            pending.append((normalized, value, raw_bytes, now))
            cutoff = now - self.config.window_seconds
            pending[:] = [item for item in pending if item[3] >= cutoff]
            if len(pending) > self.config.max_pending:
                del pending[: len(pending) - self.config.max_pending]

            signals = {name: reading for name, (reading, _) in readings.items()}
            if len(signals) < self.config.min_aps:
                return {
                    "estado": "recibido",
                    "usado": True,
                    "dispositivo": device,
                    "aps": len(signals),
                    "esperando": "mas BSSID conocidos",
                }

            prediction = self._model.predict(signals)
            if prediction is None:
                return {
                    "estado": "recibido",
                    "usado": True,
                    "dispositivo": device,
                    "aps": len(signals),
                    "esperando": "fingerprints comparables",
                }

            result = {
                "salon": prediction.room,
                "punto": prediction.point,
                "zona": prediction.zone,
                "confianza": prediction.confidence,
                "aps": prediction.aps,
                "vecinos": prediction.neighbors,
                "dispositivo": device,
                "fecha": wall.strftime("%Y-%m-%d %H:%M:%S"),
                "fecha_iso": wall.isoformat(timespec="seconds"),
            }
            self._latest[device] = result
            self._last_global = result
            emitted = self._maybe_emit(device, prediction, wall, now)
            return {
                "estado": "recibido",
                "usado": True,
                "ubicacion": result,
                "ventana_enviada": emitted,
            }

    def _maybe_emit(
        self,
        device: str,
        prediction: Prediction,
        wall: datetime,
        now: float,
    ) -> bool:
        last = self._last_emit.get(device)
        if last is not None and now - last < self.config.window_seconds:
            return False

        pending = [
            item
            for item in self._pending[device]
            if now - item[3] <= self.config.window_seconds
        ]
        if not pending:
            return False

        aggregated = aggregate_readings(
            [(bssid, rssi) for bssid, rssi, _, _ in pending]
        )
        window_end = wall.astimezone(timezone.utc)
        window_start = window_end - timedelta(seconds=self.config.window_seconds)

        self._window_seq[device] += 1
        window_id = (
            f"w-{device}-{window_end.strftime('%Y%m%dT%H%M%SZ')}-"
            f"{self._window_seq[device]:04d}"
        )
        payload: dict[str, Any] = {
            "window_id": window_id,
            "device_id": device,
            "session_id": self._session_id(device),
            "window_start": _iso_z(window_start),
            "window_end": _iso_z(window_end),
            "model_version": self._fingerprint.model,
            "fingerprint_version": self._fingerprint.version,
            "prediction": {
                "status": "estimated",
                "room": prediction.room,
                "point": prediction.point,
                "zone": prediction.zone,
                "confidence": prediction.confidence,
            },
            "readings_agg": [item.to_dict() for item in aggregated],
        }
        raw_bytes = sum(item[2] for item in pending)
        payload["metrics"] = {
            "raw_bytes": raw_bytes,
            "sent_bytes": 0,
            "readings_raw": len(pending),
            "readings_agg": len(aggregated),
        }
        payload["metrics"]["sent_bytes"] = len(
            canonical_json(payload).encode("utf-8")
        )

        self._store_window(window_id, payload, prediction)
        if self.config.cloud_url:
            self._outbox.enqueue(window_id, payload, now=wall.timestamp())

        self._last_emit[device] = now
        self._pending[device] = []
        return True

    def _store_window(
        self,
        window_id: str,
        payload: Mapping[str, Any],
        prediction: Prediction,
    ) -> None:
        with closing(
            sqlite3.connect(str(self.config.db_path), timeout=10)
        ) as db, db:
            db.execute(
                """
                INSERT OR IGNORE INTO windows (
                    window_id, device_id, session_id, window_start, window_end,
                    model_version, fingerprint_version, room, point, zone,
                    confidence, aps, neighbors, readings_agg, payload, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    window_id,
                    payload["device_id"],
                    payload["session_id"],
                    payload["window_start"],
                    payload["window_end"],
                    payload["model_version"],
                    payload["fingerprint_version"],
                    prediction.room,
                    prediction.point,
                    prediction.zone,
                    prediction.confidence,
                    prediction.aps,
                    prediction.neighbors,
                    canonical_json(payload["readings_agg"]),
                    canonical_json(payload),
                    _iso_z(datetime.now(timezone.utc)),
                ),
            )

    def apply_fingerprint(self, fingerprint: Fingerprint) -> None:
        with self._lock:
            self._fingerprint = fingerprint
            self._model = KnnModel(
                fingerprint,
                KnnConfig(min_aps=self.config.min_aps),
            )
            self._layout = self._build_layout(fingerprint)

    def sync_model(self) -> SyncResult | None:
        if self._model_sync is None:
            return None
        result = self._model_sync.sync()
        if result.updated:
            current = self._model_sync.current()
            if current is not None:
                self.apply_fingerprint(current)
        return result

    def status(self) -> dict[str, Any]:
        with self._lock:
            sync_status = (
                self._model_sync.status() if self._model_sync else None
            )
            return {
                "listo": True,
                "referencias": len(self._fingerprint.references),
                "bssids": len(self._fingerprint.bssids),
                "lista_bssids": sorted(self._fingerprint.bssids),
                "plano": self._layout,
                "puerto": self.config.port,
                "ventana_segundos": self.config.window_seconds,
                "min_aps": self.config.min_aps,
                "fingerprint_version": self._fingerprint.version,
                "model_version": self._fingerprint.model,
                "outbox_pendientes": self._outbox.pending_count(),
                "cloud_habilitado": bool(self.config.cloud_url),
                "sync": sync_status,
            }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            diagnostics: dict[str, dict[str, Any]] = {}
            for device, stats in self._stats.items():
                active = {
                    bssid
                    for bssid, (_, stamp) in self._readings[device].items()
                    if now - stamp <= self.config.window_seconds
                }
                diagnostics[device] = {**stats, "aps_ventana": len(active)}
            return {
                "ultima": self._last_global,
                "ubicaciones": dict(self._latest),
                "dispositivos": list(self._stats),
                "diagnostico": diagnostics,
                "lecturas": self._counter,
            }

    def history(self, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with closing(
            sqlite3.connect(str(self.config.db_path), timeout=10)
        ) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """
                SELECT window_end, device_id, room, point, zone, aps, confidence
                FROM windows
                ORDER BY window_end DESC, window_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "fecha": row["window_end"],
                "dispositivo": row["device_id"],
                "salon": row["room"],
                "punto": row["point"],
                "zona": row["zone"],
                "aps": row["aps"],
                "confianza": row["confidence"],
            }
            for row in rows
        ]


class CloudSender:
    """Send due outbox items to the cloud ingestion endpoint."""

    def __init__(
        self,
        outbox: Outbox,
        url: str,
        token: str | None = None,
        *,
        timeout: float = 10.0,
        post: Callable[[str], int] | None = None,
    ) -> None:
        self.outbox = outbox
        self.url = url
        self.token = token
        self.timeout = float(timeout)
        self._post = post or self._http_post

    def _http_post(self, payload_json: str) -> int:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(
            self.url,
            data=payload_json.encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                response.read()
                return int(response.status)
        except urllib.error.HTTPError as exc:
            exc.read()
            return int(exc.code)

    def send_once(
        self,
        *,
        limit: int = 10,
        now: float | None = None,
    ) -> dict[str, int]:
        sent = 0
        failed = 0
        for item in self.outbox.due(now=now, limit=limit):
            try:
                status = self._post(item.payload_json)
            except Exception as exc:
                self.outbox.mark_failed(
                    item.window_id,
                    str(exc),
                    now=now,
                )
                failed += 1
                continue

            if 200 <= status < 300 or status == 409:
                self.outbox.mark_sent(item.window_id)
                sent += 1
            else:
                self.outbox.mark_failed(
                    item.window_id,
                    f"HTTP {status}",
                    now=now,
                )
                failed += 1
        return {"sent": sent, "failed": failed}


FALLBACK_HTML = (
    "<!doctype html><html lang='es'><head><meta charset='utf-8'>"
    "<title>Fog IPS</title></head><body><h1>Fog IPS</h1>"
    "<pre id='out'>Cargando...</pre><script>"
    "fetch('/api/estado').then(r=>r.json()).then(x=>"
    "document.getElementById('out').textContent=JSON.stringify(x,null,2));"
    "</script></body></html>"
)


def load_dashboard_html() -> str:
    legacy = (
        Path(__file__).resolve().parents[1]
        / "procesamiento"
        / "datos_entrada"
        / "servidor_ips.py"
    )
    try:
        source = legacy.read_text(encoding="utf-8")
        marker = "HTML = r'''"
        start = source.index(marker) + len(marker)
        end = source.index("'''", start)
        return source[start:end]
    except (OSError, ValueError):
        return FALLBACK_HTML


class FogRequestHandler(BaseHTTPRequestHandler):
    service: FogService
    dashboard_html: str = FALLBACK_HTML

    def log_message(self, fmt: str, *args: Any) -> None:
        if self.path.startswith(
            ("/api/ubicacion", "/api/historial", "/api/estado")
        ):
            return
        super().log_message(fmt, *args)

    def _respond(
        self,
        payload: Any,
        status: int = 200,
        *,
        html: bool = False,
    ) -> None:
        body = (
            payload if html else json.dumps(payload, ensure_ascii=False)
        ).encode("utf-8")
        self.send_response(status)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8" if html else "application/json; charset=utf-8",
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self._respond(self.dashboard_html, html=True)
        if parsed.path == "/api/estado":
            return self._respond(self.service.status())
        if parsed.path == "/api/ubicacion":
            return self._respond(self.service.snapshot())
        if parsed.path == "/api/historial":
            query = parse_qs(parsed.query)
            try:
                limit = int(query.get("limit", ["50"])[0])
            except ValueError:
                limit = 50
            return self._respond(self.service.history(limit))
        return self._respond({"error": "Ruta inexistente"}, 404)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/reading":
            return self._respond(
                {"error": "Ruta inexistente. Usa POST /api/reading"},
                404,
            )
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                return self._respond({"error": "Tamano de JSON invalido"}, 400)
            payload = json.loads(self.rfile.read(length))
            device = str(payload["device_id"]).strip()[:80]
            bssid = str(payload["router_bssid"]).strip().lower()
            rssi = float(payload["rssi"])
            if (
                not device
                or not BSSID_REGEX.fullmatch(bssid)
                or not math.isfinite(rssi)
                or not -120 <= rssi <= 0
            ):
                raise ValueError("Valores invalidos")
        except (KeyError, ValueError, TypeError, json.JSONDecodeError):
            return self._respond(
                {"error": "JSON esperado: device_id, router_bssid, rssi"},
                400,
            )

        try:
            result = self.service.process_reading(
                device,
                bssid,
                rssi,
                raw_bytes=length,
            )
        except ValueError:
            return self._respond({"error": "Valores invalidos"}, 400)
        return self._respond(result)


class FogHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def build_service(
    config: FogConfig,
    *,
    clock: Callable[[], float] = time.monotonic,
    wall_clock: Callable[[], datetime] | None = None,
) -> tuple[FogService, CloudSender | None, ModelSync | None]:
    outbox = Outbox(config.db_path)
    model_sync: ModelSync | None = None
    if config.sync_url:
        model_sync = ModelSync(
            config.cache_dir,
            config.sync_url,
            token=config.sync_token,
            timeout=config.request_timeout,
        )
        fingerprint = model_sync.load_active(
            config.fingerprint_path,
            fallback_version=config.fingerprint_version,
            fallback_model=config.model,
        )
    else:
        fingerprint = load_fingerprint(
            config.fingerprint_path,
            version=config.fingerprint_version,
            model=config.model,
        )

    service = FogService(
        config,
        fingerprint,
        outbox,
        model_sync=model_sync,
        clock=clock,
        wall_clock=wall_clock,
    )
    sender: CloudSender | None = None
    if config.cloud_url:
        sender = CloudSender(
            outbox,
            config.cloud_url,
            config.cloud_token,
            timeout=config.request_timeout,
        )
    return service, sender, model_sync


def _outbox_loop(
    sender: CloudSender,
    interval: float,
    stop: threading.Event,
) -> None:
    while not stop.is_set():
        try:
            sender.send_once()
        except Exception:
            pass
        stop.wait(interval)


def _sync_loop(
    service: FogService,
    interval: float,
    stop: threading.Event,
) -> None:
    while not stop.is_set():
        try:
            result = service.sync_model()
            if result is not None and result.updated:
                print(
                    f"[SYNC] fingerprint {result.version} activado",
                    flush=True,
                )
            elif result is not None and result.error:
                print(f"[SYNC] error: {result.error}", flush=True)
        except Exception as exc:
            print(f"[SYNC] error inesperado: {exc}", flush=True)
        stop.wait(interval)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fog node for the Wi-Fi IPS project.",
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default=None)
    parser.add_argument("--fingerprint", default=None)
    parser.add_argument("--cache-dir", default=None)
    parser.add_argument("--window-seconds", type=float, default=15.0)
    parser.add_argument("--min-aps", type=int, default=2)
    parser.add_argument("--cloud-url", default=None)
    parser.add_argument("--cloud-token", default=None)
    parser.add_argument("--sync-url", default=None)
    parser.add_argument("--sync-token", default=None)
    parser.add_argument("--sync-interval", type=float, default=300.0)
    parser.add_argument("--outbox-interval", type=float, default=5.0)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    root = Path(__file__).resolve().parents[1]
    config = FogConfig(
        host=args.host,
        port=args.port,
        db_path=Path(args.db) if args.db else root / "fog" / "fog.sqlite3",
        fingerprint_path=(
            Path(args.fingerprint)
            if args.fingerprint
            else root / "procesamiento" / "datos_entrada" / "fingerprint.csv"
        ),
        cache_dir=(
            Path(args.cache_dir)
            if args.cache_dir
            else root / "fog" / "cache"
        ),
        window_seconds=args.window_seconds,
        min_aps=args.min_aps,
        cloud_url=args.cloud_url,
        cloud_token=args.cloud_token or os.environ.get("FOG_CLOUD_TOKEN"),
        sync_url=args.sync_url,
        sync_token=args.sync_token or os.environ.get("FOG_SYNC_TOKEN"),
        sync_interval=args.sync_interval,
        outbox_interval=args.outbox_interval,
    )
    service, sender, model_sync = build_service(config)

    stop = threading.Event()
    if sender is not None:
        threading.Thread(
            target=_outbox_loop,
            args=(sender, config.outbox_interval, stop),
            daemon=True,
        ).start()
    if model_sync is not None:
        threading.Thread(
            target=_sync_loop,
            args=(service, config.sync_interval, stop),
            daemon=True,
        ).start()

    FogRequestHandler.service = service
    FogRequestHandler.dashboard_html = load_dashboard_html()
    server = FogHTTPServer((config.host, config.port), FogRequestHandler)

    status = service.status()
    print(
        f"Fog listo en http://{config.host}:{config.port} | "
        f"fingerprint={status['fingerprint_version']} | "
        f"APs={status['bssids']}",
        flush=True,
    )
    print(
        "Android: POST /api/reading | Dashboard: / | "
        f"Cloud: {config.cloud_url or 'deshabilitado'}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
