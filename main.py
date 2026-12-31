"""Meleven GameAssist — Ultra-Compact Mouse Macro, Rapid-Fire (F8), LoL/CS2 Auto-Accept & Süre/Sayaçlar (Port 47120)."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
PORT = 47120

sys.path.insert(0, str(BASE_DIR))
from custom_timers import CUSTOM_TIMERS
from lock_timer import LOCK_TIMER
from lol_auto_accept import LOL_AUTO_ACCEPT
from storage import (
    load_profiles,
    load_rapid_fire_config,
    save_profiles,
    save_rapid_fire_config,
)
from win32_engine import Win32Engine

ENGINE = Win32Engine()


class ReusableServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _log_error(exc: BaseException) -> None:
    try:
        log_dir = Path(os.environ.get("APPDATA") or Path.home()) / "MelevenGameAssist"
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
    except Exception:
        pass


def _open_window(url: str) -> None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for exe in candidates:
        if os.path.isfile(exe):
            prof = Path(os.environ.get("APPDATA") or Path.home()) / "MelevenGameAssist" / "edge_profile"
            prof.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(
                [exe, f"--app={url}", f"--user-data-dir={prof}", "--window-size=490,650", "--force-dark-mode"],
                creationflags=0x00000008,
            )
            return
    import webbrowser
    webbrowser.open(url)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        try:
            clen = int(self.headers.get("Content-Length") or "0")
            if clen <= 0:
                return {}
            return json.loads(self.rfile.read(clen).decode("utf-8", errors="ignore"))
        except Exception:
            return {}

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            raw = (WEB_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return

        if path in ("/favicon.ico", "/icon-192.png"):
            f = WEB_DIR / path.lstrip("/")
            if f.is_file():
                raw = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png" if path.endswith(".png") else "image/x-icon")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

        if path == "/api/status":
            self._send_json({
                "ok": True,
                "macro": ENGINE.get_macro_status(),
                "rapidFire": ENGINE.get_rapid_fire(),
                "game": LOL_AUTO_ACCEPT.get_status(),
                "lockTimer": LOCK_TIMER.get_status(),
                "customTimers": CUSTOM_TIMERS.get_snapshot(),
                "profiles": load_profiles(),
            })
            return

        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        data = self._read_json()

        if path == "/api/rapid-fire":
            patch: dict[str, Any] = {}
            for k in ("enabled", "leftEnabled", "rightEnabled", "hotkeyEnabled"):
                if k in data:
                    patch[k] = bool(data[k])
            if "holdDelayMs" in data:
                patch["holdDelayMs"] = int(data["holdDelayMs"])
            if "intervalMs" in data:
                patch["intervalMs"] = int(data["intervalMs"])
            elif "cps" in data:
                cps = max(3, min(50, int(data["cps"])))
                patch["intervalMs"] = max(20, min(300, round(1000 / cps)))
            st = ENGINE.update_rapid_fire(patch)
            save_rapid_fire_config(st)
            self._send_json({"ok": True, "rapidFire": st})
            return

        if path == "/api/mouse/macros/toggle":
            ENGINE.set_macro_engine_active(bool(data.get("active", False)))
            self._send_json({"ok": True, "macro": ENGINE.get_macro_status()})
            return

        if path == "/api/mouse/macros/save":
            macros = data.get("macros") if isinstance(data.get("macros"), list) else []
            profs = load_profiles()
            if profs:
                profs[0]["macros"] = macros
                save_profiles(profs)
            ENGINE.update_macros(macros)
            self._send_json({"ok": True, "macro": ENGINE.get_macro_status()})
            return

        if path == "/api/game/auto-accept":
            res = LOL_AUTO_ACCEPT.configure(
                enabled=data.get("enabled") if "enabled" in data else None,
                delay_sec=data.get("delaySec") if "delaySec" in data else None,
                lol_enabled=data.get("lolEnabled") if "lolEnabled" in data else None,
                cs2_enabled=data.get("cs2Enabled") if "cs2Enabled" in data else None,
            )
            self._send_json(res)
            return

        if path == "/api/timer/start":
            res = LOCK_TIMER.start(
                seconds=int(data.get("seconds") or 1800),
                action=str(data.get("action") or "lock"),
                password=str(data.get("password") or ""),
            )
            self._send_json(res)
            return

        if path == "/api/timer/cancel":
            res = LOCK_TIMER.cancel(password=str(data.get("password") or ""))
            self._send_json(res)
            return

        if path == "/api/custom-timers/save":
            self._send_json(CUSTOM_TIMERS.save_timer(data))
            return

        if path == "/api/custom-timers/control":
            self._send_json(CUSTOM_TIMERS.control_timer(str(data.get("id") or ""), str(data.get("action") or "")))
            return

        self.send_error(404)


def main() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.25)
    already_up = s.connect_ex(("127.0.0.1", PORT)) == 0
    s.close()
    url = f"http://127.0.0.1:{PORT}/"
    if already_up:
        _open_window(url)
        return

    profs = load_profiles()
    if profs and isinstance(profs[0].get("macros"), list):
        ENGINE.update_macros(profs[0]["macros"])
    rf_cfg = load_rapid_fire_config()
    if isinstance(rf_cfg, dict):
        ENGINE.update_rapid_fire(rf_cfg)

    ENGINE.start()
    LOL_AUTO_ACCEPT.start(on_accepted=None)
    CUSTOM_TIMERS.start_service()

    server = ReusableServer(("127.0.0.1", PORT), Handler)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.2, _open_window, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ENGINE.stop()
        LOL_AUTO_ACCEPT.stop()
        LOCK_TIMER.stop_service()
        CUSTOM_TIMERS.stop_service()
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        _log_error(exc)
        raise
