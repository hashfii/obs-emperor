"""Lightweight Windows 11 SMTC -> HTTP/SSE bridge for OBS Now Playing overlay."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import signal
import struct
import sys
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSession as SmtcSession,
    GlobalSystemMediaTransportControlsSessionManager as SmtcManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
)
from winrt.windows.storage.streams import Buffer, InputStreamOptions

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4456
MAX_ARTWORK_BYTES = 10 * 1024 * 1024
MAX_ARTWORK_CACHE = 20
POLL_INTERVAL_SEC = 0.5
SSE_KEEPALIVE_SEC = 15.0

BASE_DIR = Path(__file__).resolve().parent
PID_FILE = BASE_DIR / "bridge.pid"

CORS_HEADERS = (
    "Access-Control-Allow-Origin: *\r\n"
    "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
    "Access-Control-Allow-Headers: Content-Type, Cache-Control\r\n"
    "Access-Control-Allow-Private-Network: true\r\n"
)

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
WS_KEEPALIVE_SEC = 20.0
WS_MAX_CLIENT_FRAME = 65536


def encode_ws_frame(opcode: int, payload: bytes = b"") -> bytes:
    """Encode an unmasked RFC 6455 server->client WebSocket frame."""
    header = bytearray([0x80 | (opcode & 0x0F)])
    n = len(payload)
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + payload


async def read_ws_frame(reader: asyncio.StreamReader) -> tuple[int, bytes] | None:
    """Read a single RFC 6455 client->server frame (handles masking)."""
    try:
        hdr = await asyncio.wait_for(reader.readexactly(2), timeout=WS_KEEPALIVE_SEC)
    except asyncio.TimeoutError:
        return -1, b""  # signal keepalive ping
    except (asyncio.IncompleteReadError, ConnectionError, OSError):
        return None

    opcode = hdr[0] & 0x0F
    masked = (hdr[1] & 0x80) != 0
    length = hdr[1] & 0x7F

    try:
        if length == 126:
            ext = await asyncio.wait_for(reader.readexactly(2), timeout=5.0)
            length = struct.unpack("!H", ext)[0]
        elif length == 127:
            ext = await asyncio.wait_for(reader.readexactly(8), timeout=5.0)
            length = struct.unpack("!Q", ext)[0]

        if length > WS_MAX_CLIENT_FRAME:
            return None

        mask_key = await asyncio.wait_for(reader.readexactly(4), timeout=5.0) if masked else b""
        payload = await asyncio.wait_for(reader.readexactly(length), timeout=5.0) if length > 0 else b""
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError):
        return None

    if masked and payload:
        payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))

    return opcode, payload

BROWSER_KEYWORDS = ("brave", "chrome", "msedge", "edge", "firefox", "opera", "vivaldi", "arc")


def now_ms() -> int:
    return int(time.time() * 1000)


def idle_payload(server_time_ms: int | None = None) -> dict[str, Any]:
    ts = now_ms() if server_time_ms is None else server_time_ms
    return {
        "active": False,
        "status": "idle",
        "source": "media",
        "sourceLabel": "Now Playing",
        "title": "",
        "artist": "",
        "album": "",
        "artworkId": "",
        "artworkUrl": "",
        "durationMs": 0,
        "positionMs": 0,
        "anchorServerTimeMs": 0,
        "serverNowMs": ts,
        "playbackRate": 1.0,
        "isLive": False,
    }


def sniff_mime(data: bytes, raw_content_type: str = "") -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"BM":
        return "image/bmp"

    first = (raw_content_type or "").split(",")[0].split(";")[0].strip().lower()
    if first in ("image/jpg", "image/jpe", "image/pjpeg"):
        return "image/jpeg"
    if first.startswith("image/"):
        return first
    return "application/octet-stream"


def parse_image_dimensions(data: bytes) -> tuple[int, int]:
    """Pure-Python width/height parser for PNG, JPEG, and WebP."""
    try:
        # PNG
        if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)

        # JPEG
        if len(data) >= 4 and data[:2] == b"\xff\xd8":
            i = 2
            n = len(data)
            while i < n - 1:
                while i < n and data[i] != 0xFF:
                    i += 1
                while i < n and data[i] == 0xFF:
                    i += 1
                if i >= n:
                    break
                marker = data[i]
                i += 1
                if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                    continue
                if i + 2 > n:
                    break
                seg_len = struct.unpack(">H", data[i : i + 2])[0]
                if seg_len < 2 or i + seg_len > n:
                    break
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if i + 7 <= n:
                        h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                        return int(w), int(h)
                    break
                i += seg_len

        # WebP
        if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            chunk = data[12:16]
            if chunk == b"VP8X" and len(data) >= 30:
                w = 1 + int.from_bytes(data[24:27], "little")
                h = 1 + int.from_bytes(data[27:30], "little")
                return w, h
            if chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
                w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
                return int(w), int(h)
            if chunk == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
                bits = struct.unpack("<I", data[21:25])[0]
                w = (bits & 0x3FFF) + 1
                h = ((bits >> 14) & 0x3FFF) + 1
                return int(w), int(h)
    except Exception:
        pass
    return 0, 0


def is_square(w: int, h: int) -> bool:
    if w <= 0 or h <= 0:
        return False
    ratio = w / h
    return 0.90 <= ratio <= 1.10


def classify_source(aumid: str, album: str, art_w: int, art_h: int) -> tuple[str, str, int]:
    lower = (aumid or "").lower()
    if "applemusic" in lower or "itunes" in lower:
        return "apple-music", "Apple Music", 10
    if "youtubemusic" in lower or "music.youtube" in lower:
        return "youtube-music", "YouTube Music", 8
    if "spotify" in lower:
        return "spotify", "Spotify", 7
    if any(b in lower for b in BROWSER_KEYWORDS):
        if album or is_square(art_w, art_h):
            return "youtube-music", "YouTube Music", 8
        return "youtube", "YouTube", 6
    return "media", "Now Playing", 2


def normalize_metadata(source: str, raw_title: str, raw_artist: str, raw_album: str) -> tuple[str, str, str]:
    title = (raw_title or "").strip()
    artist = (raw_artist or "").strip()
    album = (raw_album or "").strip()

    if source == "apple-music":
        if album:
            for sep in (" \u2014 ", " - "):
                suffix = f"{sep}{album}"
                if artist.endswith(suffix):
                    artist = artist[: -len(suffix)].strip()
                    break
        elif " \u2014 " in artist:
            left, right = artist.split(" \u2014 ", 1)
            if left.strip() and right.strip():
                artist = left.strip()
                album = right.strip()

    if source in ("youtube", "youtube-music") and artist.endswith(" - Topic"):
        artist = artist[: -len(" - Topic")].strip()

    return title, artist, album


def timedelta_to_ms(td: Any) -> int:
    if td is None:
        return 0
    try:
        return int(round(td.total_seconds() * 1000.0))
    except Exception:
        return 0


def datetime_to_ms(dt: Any) -> int:
    if dt is None:
        return 0
    try:
        if getattr(dt, "year", 0) <= 2000:
            return 0
        return int(round(dt.timestamp() * 1000.0))
    except Exception:
        return 0


def status_label_and_weight(playback_status: int) -> tuple[str, int]:
    if playback_status == PlaybackStatus.PLAYING.value:
        return "playing", 100
    if playback_status == PlaybackStatus.PAUSED.value:
        return "paused", 50
    if playback_status == PlaybackStatus.CHANGING.value:
        return "paused", 40
    return "idle", 0


class ArtworkCache:
    def __init__(self, max_entries: int = MAX_ARTWORK_CACHE) -> None:
        self._max = max_entries
        self._by_id: OrderedDict[str, tuple[str, bytes, int, int, str]] = OrderedDict()
        self._by_track: OrderedDict[tuple[str, str, str, str], str] = OrderedDict()

    def get(self, artwork_id: str) -> tuple[str, bytes, int, int, str] | None:
        entry = self._by_id.get(artwork_id)
        if entry is not None:
            self._by_id.move_to_end(artwork_id)
        return entry

    def get_data_url(self, artwork_id: str) -> str:
        if not artwork_id:
            return ""
        entry = self.get(artwork_id)
        return entry[4] if entry is not None else ""

    def get_track_artwork_id(self, track_key: tuple[str, str, str, str]) -> str | None:
        art_id = self._by_track.get(track_key)
        if art_id is not None and art_id in self._by_id:
            self._by_track.move_to_end(track_key)
            self._by_id.move_to_end(art_id)
            return art_id
        return None

    def put(self, track_key: tuple[str, str, str, str], mime: str, data: bytes, w: int, h: int) -> str:
        art_id = hashlib.sha1(data).hexdigest()[:12]
        data_url = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        self._by_id[art_id] = (mime, data, w, h, data_url)
        self._by_id.move_to_end(art_id)
        while len(self._by_id) > self._max:
            self._by_id.popitem(last=False)
        self._by_track[track_key] = art_id
        self._by_track.move_to_end(track_key)
        while len(self._by_track) > self._max * 2:
            self._by_track.popitem(last=False)
        return art_id

    def remember_empty(self, track_key: tuple[str, str, str, str]) -> None:
        # Don't cache permanently under _by_id; just let caller handle retries on change
        pass


class NowPlayingBridge:
    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self.loop: asyncio.AbstractEventLoop | None = None
        self.manager: SmtcManager | None = None
        self._manager_token: Any = None
        self._sessions: dict[str, tuple[SmtcSession, list[Any]]] = {}
        self._dirty_event = asyncio.Event()
        self._force_art_reload: set[str] = set()
        self._artwork = ArtworkCache()
        self._state: dict[str, Any] = idle_payload()
        self._broadcast_sig: tuple[Any, ...] = ()
        self._anchor_track_key: tuple[str, str, str, str] | None = None
        self._anchor_status: str = "idle"
        self._anchor_pos_ms: int = 0
        self._anchor_wall_ms: int = 0
        self._last_raw_pos_ms: int = -1
        self._last_raw_updated_ms: int = -1
        self._sse_clients: set[asyncio.StreamWriter] = set()
        self._ws_clients: dict[asyncio.StreamWriter, str] = {}
        self._stop_event = asyncio.Event()
        self._server: asyncio.AbstractServer | None = None

    def _schedule_refresh(self, force_art_aumid: str | None = None) -> None:
        loop = self.loop
        if loop is None or loop.is_closed():
            return

        def _mark() -> None:
            if force_art_aumid:
                self._force_art_reload.add(force_art_aumid)
            self._dirty_event.set()

        loop.call_soon_threadsafe(_mark)

    def _attach_session_handlers(self, session: SmtcSession) -> None:
        aumid = session.source_app_user_model_id or ""
        if aumid in self._sessions:
            return
        tokens: list[Any] = []
        try:
            t1 = session.add_media_properties_changed(
                lambda s, e, key=aumid: self._schedule_refresh(force_art_aumid=key)
            )
            t2 = session.add_playback_info_changed(lambda s, e: self._schedule_refresh())
            t3 = session.add_timeline_properties_changed(lambda s, e: self._schedule_refresh())
            tokens.extend([("media", t1), ("playback", t2), ("timeline", t3)])
        except Exception:
            pass
        self._sessions[aumid] = (session, tokens)

    def _detach_missing_sessions(self, live_aumids: set[str]) -> None:
        removed = [k for k in self._sessions if k not in live_aumids]
        for key in removed:
            sess, tokens = self._sessions.pop(key)
            for kind, tok in tokens:
                try:
                    if kind == "media":
                        sess.remove_media_properties_changed(tok)
                    elif kind == "playback":
                        sess.remove_playback_info_changed(tok)
                    elif kind == "timeline":
                        sess.remove_timeline_properties_changed(tok)
                except Exception:
                    pass

    def _sync_session_handlers(self, sessions: list[SmtcSession]) -> None:
        live_aumids: set[str] = set()
        for sess in sessions:
            aumid = sess.source_app_user_model_id or ""
            live_aumids.add(aumid)
            if aumid not in self._sessions:
                self._attach_session_handlers(sess)
        self._detach_missing_sessions(live_aumids)

    async def _read_thumbnail(self, props: Any) -> tuple[str, bytes, int, int] | None:
        thumb = getattr(props, "thumbnail", None)
        if thumb is None:
            return None
        stream = None
        try:
            stream = await thumb.open_read_async()
            size = int(stream.size)
            if size <= 0 or size > MAX_ARTWORK_BYTES:
                return None
            buf = Buffer(size)
            await stream.read_async(buf, size, InputStreamOptions.NONE)
            data = bytes(buf)
            if not data:
                return None
            raw_ct = getattr(stream, "content_type", "") or ""
            mime = sniff_mime(data, raw_ct)
            w, h = parse_image_dimensions(data)
            return mime, data, w, h
        except Exception:
            return None
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    async def _refresh_state(self) -> None:
        if self.manager is None:
            return

        force_art = set(self._force_art_reload)
        self._force_art_reload.clear()

        try:
            sessions = list(self.manager.get_sessions())
            current_session = self.manager.get_current_session()
            current_aumid = (current_session.source_app_user_model_id or "") if current_session else ""
        except Exception:
            return

        self._sync_session_handlers(sessions)

        candidates: list[tuple[int, dict[str, Any]]] = []
        for sess in sessions:
            try:
                aumid = sess.source_app_user_model_id or ""
                playback_info = sess.get_playback_info()
                pb_status_int = int(playback_info.playback_status)
                status_str, status_weight = status_label_and_weight(pb_status_int)
                if status_weight <= 0:
                    continue

                props = await sess.try_get_media_properties_async()
                raw_title = (getattr(props, "title", "") or "").strip()
                if not raw_title:
                    continue
                raw_artist = (getattr(props, "artist", "") or "").strip()
                raw_album = (getattr(props, "album_title", "") or "").strip()

                tl = sess.get_timeline_properties()
                start_ms = timedelta_to_ms(getattr(tl, "start_time", None))
                end_ms = timedelta_to_ms(getattr(tl, "end_time", None))
                pos_ms = timedelta_to_ms(getattr(tl, "position", None))
                last_updated_ms = datetime_to_ms(getattr(tl, "last_updated_time", None))

                duration_ms = max(0, end_ms - start_ms)
                elapsed_base_ms = max(0, pos_ms - start_ms)
                rate_val = getattr(playback_info, "playback_rate", None)
                playback_rate = float(rate_val) if rate_val and float(rate_val) > 0 else 1.0

                track_key = (aumid, raw_title, raw_artist, raw_album)
                art_id = "" if aumid in force_art else (self._artwork.get_track_artwork_id(track_key) or "")
                art_w, art_h = 0, 0
                if art_id:
                    cached = self._artwork.get(art_id)
                    if cached:
                        art_w, art_h = cached[2], cached[3]
                elif getattr(props, "thumbnail", None) is not None:
                    art_tuple = await self._read_thumbnail(props)
                    if art_tuple is not None:
                        mime, data, art_w, art_h = art_tuple
                        art_id = self._artwork.put(track_key, mime, data, art_w, art_h)

                source, source_label, app_bonus = classify_source(aumid, raw_album, art_w, art_h)
                title, artist, album = normalize_metadata(source, raw_title, raw_artist, raw_album)

                current_bonus = 15 if (current_aumid and aumid == current_aumid) else 0
                score = status_weight + current_bonus + app_bonus

                candidates.append(
                    (
                        score,
                        {
                            "aumid": aumid,
                            "status": status_str,
                            "source": source,
                            "sourceLabel": source_label,
                            "title": title,
                            "artist": artist,
                            "album": album,
                            "artworkId": art_id,
                            "artworkUrl": f"/artwork/{art_id}" if art_id else "",
                            "durationMs": duration_ms,
                            "elapsedBaseMs": elapsed_base_ms,
                            "lastUpdatedMs": last_updated_ms,
                            "playbackRate": playback_rate,
                            "isLive": duration_ms <= 0,
                        },
                    )
                )
            except Exception:
                continue

        ts = now_ms()
        if not candidates:
            self._anchor_track_key = None
            self._anchor_status = "idle"
            self._anchor_pos_ms = 0
            self._anchor_wall_ms = ts
            self._last_raw_pos_ms = -1
            self._last_raw_updated_ms = -1
            self._state = idle_payload(ts)
            new_sig = ("idle",)
            if new_sig != self._broadcast_sig:
                self._broadcast_sig = new_sig
                await self._broadcast(self._state)
            return

        candidates.sort(key=lambda item: item[0], reverse=True)
        best = candidates[0][1]

        track_sig = (best["source"], best["title"], best["artist"], best["album"])
        raw_pos = best["elapsedBaseMs"]
        raw_upd = best["lastUpdatedMs"]
        duration_ms = best["durationMs"]
        rate = best["playbackRate"]
        status = best["status"]

        def clamp_pos(val: int) -> int:
            if val < 0:
                return 0
            if duration_ms > 0 and val > duration_ms:
                return duration_ms
            return val

        def est_current_pos(at_ms: int) -> int:
            if self._anchor_status == "playing" and self._anchor_wall_ms > 0:
                delta = max(0, at_ms - self._anchor_wall_ms)
                return clamp_pos(int(self._anchor_pos_ms + delta * rate))
            return clamp_pos(self._anchor_pos_ms)

        prev_est_pos = est_current_pos(ts)
        track_changed = track_sig != self._anchor_track_key
        status_changed = status != self._anchor_status
        raw_changed = (raw_pos != self._last_raw_pos_ms) or (raw_upd != self._last_raw_updated_ms)
        seek_detected = False

        if track_changed:
            self._anchor_track_key = track_sig
            self._anchor_status = status
            self._anchor_pos_ms = clamp_pos(raw_pos)
            self._anchor_wall_ms = raw_upd if (raw_upd > 0 and status == "playing" and abs(ts - raw_upd) < 600_000) else ts
        elif status_changed:
            if status == "paused":
                # Freeze cleanly at current interpolated position unless raw_pos jumped significantly
                if raw_changed and abs(raw_pos - prev_est_pos) > 1500:
                    self._anchor_pos_ms = clamp_pos(raw_pos)
                else:
                    self._anchor_pos_ms = prev_est_pos
                self._anchor_wall_ms = ts
            else:
                # Resuming playing
                if raw_changed and abs(raw_pos - self._anchor_pos_ms) > 1200:
                    self._anchor_pos_ms = clamp_pos(raw_pos)
                    self._anchor_wall_ms = raw_upd if (raw_upd > 0 and abs(ts - raw_upd) < 600_000) else ts
                else:
                    self._anchor_wall_ms = ts
            self._anchor_status = status
        elif raw_changed:
            expected_from_raw = raw_pos
            wall_for_raw = ts
            if raw_upd > 0 and status == "playing" and abs(ts - raw_upd) < 600_000:
                wall_for_raw = raw_upd
                expected_from_raw = clamp_pos(int(raw_pos + max(0, ts - raw_upd) * rate))
            jump = abs(expected_from_raw - prev_est_pos)
            if jump > 1200:
                seek_detected = True
                self._anchor_pos_ms = clamp_pos(raw_pos)
                self._anchor_wall_ms = wall_for_raw
            elif status == "paused":
                self._anchor_pos_ms = clamp_pos(raw_pos)
                self._anchor_wall_ms = ts

        self._last_raw_pos_ms = raw_pos
        self._last_raw_updated_ms = raw_upd

        payload = {
            "active": True,
            "status": status,
            "source": best["source"],
            "sourceLabel": best["sourceLabel"],
            "title": best["title"],
            "artist": best["artist"],
            "album": best["album"],
            "artworkId": best["artworkId"],
            "artworkUrl": best["artworkUrl"],
            "durationMs": duration_ms,
            "positionMs": clamp_pos(self._anchor_pos_ms),
            "anchorServerTimeMs": self._anchor_wall_ms,
            "serverNowMs": ts,
            "playbackRate": rate,
            "isLive": best["isLive"],
        }
        self._state = payload

        new_sig = (
            payload["active"],
            payload["status"],
            payload["source"],
            payload["title"],
            payload["artist"],
            payload["album"],
            payload["artworkId"],
            payload["durationMs"],
            payload["isLive"],
        )
        if new_sig != self._broadcast_sig or seek_detected:
            self._broadcast_sig = new_sig
            await self._broadcast(payload)

    def _current_snapshot(self, include_artwork_data: bool = False) -> dict[str, Any]:
        snap = dict(self._state)
        snap["serverNowMs"] = now_ms()
        if include_artwork_data:
            art_id = snap.get("artworkId") or ""
            data_url = self._artwork.get_data_url(art_id)
            if data_url:
                snap["artworkDataUrl"] = data_url
        return snap

    def _build_ws_payload(self, base_payload: dict[str, Any], last_art_id: str) -> tuple[bytes, str]:
        snap = dict(base_payload)
        snap["serverNowMs"] = now_ms()
        art_id = snap.get("artworkId") or ""
        new_last_art = art_id
        if art_id and art_id != last_art_id:
            data_url = self._artwork.get_data_url(art_id)
            if data_url:
                snap["artworkDataUrl"] = data_url
        raw = json.dumps(snap, ensure_ascii=False).encode("utf-8")
        return encode_ws_frame(0x1, raw), new_last_art

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        if self._sse_clients:
            chunk = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
            dead_sse: list[asyncio.StreamWriter] = []
            for writer in list(self._sse_clients):
                try:
                    writer.write(chunk)
                    await writer.drain()
                except Exception:
                    dead_sse.append(writer)
            for writer in dead_sse:
                self._sse_clients.discard(writer)
                try:
                    writer.close()
                except Exception:
                    pass

        if self._ws_clients:
            dead_ws: list[asyncio.StreamWriter] = []
            for writer, last_art_id in list(self._ws_clients.items()):
                try:
                    frame, next_art_id = self._build_ws_payload(payload, last_art_id)
                    writer.write(frame)
                    await writer.drain()
                    if writer in self._ws_clients:
                        self._ws_clients[writer] = next_art_id
                except Exception:
                    dead_ws.append(writer)
            for writer in dead_ws:
                self._ws_clients.pop(writer, None)
                try:
                    writer.close()
                except Exception:
                    pass

    async def _monitor_loop(self) -> None:
        self.manager = await SmtcManager.request_async()
        try:
            self._manager_token = self.manager.add_sessions_changed(
                lambda m, e: self._schedule_refresh()
            )
        except Exception:
            pass

        await self._refresh_state()

        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._dirty_event.wait(), timeout=POLL_INTERVAL_SEC)
                self._dirty_event.clear()
                # Small debounce so simultaneous WinRT bursts coalesce into 1 read
                await asyncio.sleep(0.06)
                self._dirty_event.clear()
            except asyncio.TimeoutError:
                pass
            if self._stop_event.is_set():
                break
            await self._refresh_state()

    async def _send_response(
        self,
        writer: asyncio.StreamWriter,
        status_line: str,
        content_type: str,
        body: bytes,
        extra_headers: str = "",
    ) -> None:
        headers = (
            f"HTTP/1.1 {status_line}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"{CORS_HEADERS}"
            f"{extra_headers}"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii")
        writer.write(headers + body)
        await writer.drain()

    async def _handle_sse(self, writer: asyncio.StreamWriter) -> None:
        headers = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/event-stream; charset=utf-8\r\n"
            "Cache-Control: no-cache\r\n"
            "Connection: keep-alive\r\n"
            "X-Accel-Buffering: no\r\n"
            f"{CORS_HEADERS}"
            "\r\n"
        ).encode("ascii")
        writer.write(headers)
        initial = f"data: {json.dumps(self._current_snapshot(), ensure_ascii=False)}\n\n".encode("utf-8")
        writer.write(initial)
        await writer.drain()

        self._sse_clients.add(writer)
        try:
            while not self._stop_event.is_set():
                await asyncio.sleep(SSE_KEEPALIVE_SEC)
                if self._stop_event.is_set():
                    break
                writer.write(b": keepalive\n\n")
                await writer.drain()
        except Exception:
            pass
        finally:
            self._sse_clients.discard(writer)

    async def _handle_ws(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        req_headers: dict[str, str],
    ) -> None:
        ws_key = req_headers.get("sec-websocket-key", "").strip()
        if not ws_key:
            await self._send_response(writer, "400 Bad Request", "text/plain", b"Missing Sec-WebSocket-Key")
            return

        accept_src = (ws_key + WS_GUID).encode("ascii")
        accept_val = base64.b64encode(hashlib.sha1(accept_src).digest()).decode("ascii")
        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept_val}\r\n"
            "\r\n"
        ).encode("ascii")
        writer.write(handshake)
        await writer.drain()

        # Send immediate full snapshot (including artworkDataUrl if available)
        init_frame, sent_art_id = self._build_ws_payload(self._state, "")
        writer.write(init_frame)
        await writer.drain()
        self._ws_clients[writer] = sent_art_id

        try:
            while not self._stop_event.is_set():
                res = await read_ws_frame(reader)
                if res is None:
                    break
                opcode, payload = res
                if opcode == -1:
                    # Keepalive ping
                    writer.write(encode_ws_frame(0x9, b"hb"))
                    await writer.drain()
                elif opcode == 0x8:
                    # Close frame
                    try:
                        writer.write(encode_ws_frame(0x8, b""))
                        await writer.drain()
                    except Exception:
                        pass
                    break
                elif opcode == 0x9:
                    # Ping -> Pong
                    writer.write(encode_ws_frame(0xA, payload[:125]))
                    await writer.drain()
                elif opcode == 0x1:
                    cmd = payload.decode("utf-8", errors="ignore").strip().lower()
                    if cmd == "sync":
                        last_art = self._ws_clients.get(writer, "")
                        frame, next_art = self._build_ws_payload(self._state, last_art)
                        writer.write(frame)
                        await writer.drain()
                        self._ws_clients[writer] = next_art
        except Exception:
            pass
        finally:
            self._ws_clients.pop(writer, None)

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
            if not raw_line:
                return
            parts = raw_line.decode("latin-1", errors="ignore").strip().split(" ")
            if len(parts) < 2:
                return
            method = parts[0].upper()
            raw_path = parts[1].split("?", 1)[0]

            # Parse headers into lowercase dict
            req_headers: dict[str, str] = {}
            while True:
                hline = await asyncio.wait_for(reader.readline(), timeout=5.0)
                if not hline or hline in (b"\r\n", b"\n"):
                    break
                hstr = hline.decode("latin-1", errors="ignore").strip()
                if ":" in hstr:
                    k, v = hstr.split(":", 1)
                    req_headers[k.strip().lower()] = v.strip()

            try:
                content_length = int(req_headers.get("content-length", "0"))
            except ValueError:
                content_length = 0
            if content_length > 0 and content_length <= 65536:
                await asyncio.wait_for(reader.readexactly(content_length), timeout=5.0)

            if method == "OPTIONS":
                await self._send_response(writer, "204 No Content", "text/plain", b"")
                return

            if method == "GET" and raw_path == "/ws" and req_headers.get("upgrade", "").lower() == "websocket":
                await self._handle_ws(reader, writer, req_headers)
                return

            if method == "GET" and raw_path == "/health":
                body = json.dumps({"ok": True, "port": self.port, "pid": os.getpid()}).encode("utf-8")
                await self._send_response(
                    writer, "200 OK", "application/json; charset=utf-8", body, "Cache-Control: no-store\r\n"
                )
                return

            if method == "GET" and raw_path == "/now-playing":
                body = json.dumps(self._current_snapshot(), ensure_ascii=False).encode("utf-8")
                await self._send_response(
                    writer, "200 OK", "application/json; charset=utf-8", body, "Cache-Control: no-store\r\n"
                )
                return

            if method == "GET" and raw_path == "/events":
                await self._handle_sse(writer)
                return

            if method == "GET" and raw_path.startswith("/artwork/"):
                art_id = raw_path[len("/artwork/") :].strip()
                entry = self._artwork.get(art_id)
                if entry is None:
                    await self._send_response(writer, "404 Not Found", "text/plain", b"Not Found")
                    return
                mime, data = entry[0], entry[1]
                await self._send_response(
                    writer,
                    "200 OK",
                    mime,
                    data,
                    "Cache-Control: public, max-age=86400\r\n",
                )
                return

            if method == "POST" and raw_path == "/shutdown":
                body = json.dumps({"ok": True, "stopping": True}).encode("utf-8")
                await self._send_response(writer, "200 OK", "application/json; charset=utf-8", body)
                self._stop_event.set()
                self._dirty_event.set()
                return

            await self._send_response(writer, "404 Not Found", "text/plain", b"Not Found")
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    def _cleanup_handlers(self) -> None:
        self._detach_missing_sessions(set())
        if self.manager is not None and self._manager_token is not None:
            try:
                self.manager.remove_sessions_changed(self._manager_token)
            except Exception:
                pass
            self._manager_token = None

    async def run(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._server = await asyncio.start_server(self._handle_client, self.host, self.port)

        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        monitor_task = asyncio.create_task(self._monitor_loop())

        for sig_name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, sig_name, None)
            if sig is not None:
                try:
                    self.loop.add_signal_handler(sig, self._stop_event.set)
                except NotImplementedError:
                    pass

        try:
            await self._stop_event.wait()
        finally:
            self._cleanup_handlers()
            monitor_task.cancel()
            try:
                await monitor_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

            for writer in list(self._sse_clients):
                try:
                    writer.close()
                except Exception:
                    pass
            self._sse_clients.clear()

            for writer in list(self._ws_clients):
                try:
                    writer.write(encode_ws_frame(0x8, b""))
                    writer.close()
                except Exception:
                    pass
            self._ws_clients.clear()

            if self._server is not None:
                self._server.close()
                try:
                    await self._server.wait_closed()
                except Exception:
                    pass

            try:
                if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    PID_FILE.unlink()
            except Exception:
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Windows SMTC Now Playing bridge for OBS")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=int(os.environ.get("NOW_PLAYING_PORT", DEFAULT_PORT)))
    args = parser.parse_args()

    bridge = NowPlayingBridge(host=args.host, port=args.port)
    try:
        asyncio.run(bridge.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
