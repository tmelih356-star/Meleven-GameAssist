"""Password-protected Lock Screen / PC Shutdown Countdown Timer for Meleven GameAssist.
Shares the user's local password stored in %AppData%\\M11.driver\\app_settings.json.
Requires password for ANY change (cancel, restart, or duration edit) while active!
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Any

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_user32 = ctypes.WinDLL("user32", use_last_error=True)
DEFAULT_LOCK_PASSWORD = "1234"


def _settings_path() -> Path:
    base = Path(os.environ.get("APPDATA") or str(Path.home())) / "M11.driver"
    base.mkdir(parents=True, exist_ok=True)
    return base / "app_settings.json"


def get_lock_password() -> str:
    try:
        p = _settings_path()
        if p.is_file():
            raw = json.loads(p.read_text(encoding="utf-8"))
            pw = str(raw.get("lockPassword") or "").strip()
            if pw:
                return pw
    except Exception:
        pass
    return DEFAULT_LOCK_PASSWORD


class LockTimerManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False
        self._action = "lock"  # "lock" | "shutdown"
        self._total_sec = 0
        self._end_ts = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="GameAssistLockTimer", daemon=True)
        self._thread.start()

    def start(self, seconds: int, action: str = "lock", password: str = "") -> dict[str, Any]:
        sec = max(5, min(86400, int(seconds)))
        act = "shutdown" if str(action or "lock").lower() == "shutdown" else "lock"
        with self._lock:
            if self._active:
                expected = get_lock_password()
                if password.strip() != expected:
                    return {
                        "ok": False,
                        "requirePassword": True,
                        "error": "Süre aktifken değişiklik yapmak için şifre gerekli!",
                        **self._status_unlocked(),
                    }
            self._active = True
            self._action = act
            self._total_sec = sec
            self._end_ts = time.monotonic() + sec
        return {"ok": True, "message": f"{'PC Kapatma' if act == 'shutdown' else 'Ekran Kilidi'} sayacı başlatıldı!", **self.get_status()}

    def cancel(self, password: str = "") -> dict[str, Any]:
        with self._lock:
            if not self._active:
                return {"ok": True, "message": "Aktif süre yok.", **self._status_unlocked()}
            expected = get_lock_password()
            if password.strip() != expected:
                return {
                    "ok": False,
                    "requirePassword": True,
                    "error": "Hatalı şifre! Süre çalışmaya devam ediyor.",
                    **self._status_unlocked(),
                }
            was_shutdown = self._action == "shutdown"
            self._active = False
            self._total_sec = 0
            self._end_ts = 0.0
            msg = "Şifre doğrulandı — PC kapatma iptal edildi." if was_shutdown else "Şifre doğrulandı — ekran kilidi iptal edildi."
            return {"ok": True, "message": msg, **self._status_unlocked()}

    def _status_unlocked(self) -> dict[str, Any]:
        act_lbl = "PC Kapatma" if self._action == "shutdown" else "Ekran Kilidi"
        if not self._active:
            return {
                "active": False,
                "action": self._action,
                "actionLabel": act_lbl,
                "remainingSeconds": 0,
                "totalSeconds": 0,
                "formatted": "00:00",
            }
        rem = max(0, int(round(self._end_ts - time.monotonic())))
        hrs, r = divmod(rem, 3600)
        mins, secs = divmod(r, 60)
        fmt = f"{hrs:02d}:{mins:02d}:{secs:02d}" if hrs > 0 else f"{mins:02d}:{secs:02d}"
        return {
            "active": True,
            "action": self._action,
            "actionLabel": act_lbl,
            "remainingSeconds": rem,
            "totalSeconds": self._total_sec,
            "formatted": fmt,
        }

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_unlocked()

    def stop_service(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            trig = ""
            with self._lock:
                if self._active and time.monotonic() >= self._end_ts:
                    self._active = False
                    self._total_sec = 0
                    self._end_ts = 0.0
                    trig = self._action
            if trig == "shutdown":
                try:
                    subprocess.Popen(["shutdown", "/s", "/t", "0", "/f"], creationflags=NO_WINDOW)
                except Exception:
                    pass
            elif trig == "lock":
                try:
                    _user32.LockWorkStation()
                except Exception:
                    pass
            time.sleep(0.25)


LOCK_TIMER = LockTimerManager()
