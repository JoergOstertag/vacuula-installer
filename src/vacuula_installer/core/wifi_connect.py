"""Connect this computer to the robot's own (open) Wi-Fi on request.

Gen2/Gen3 robots are set up through their access point "Neato-<mac>",
which has no password. Normally the user joins it by hand; the button on
the pre-wifi page calls :func:`connect_open_wifi` instead. Detecting that
the robot is reachable stays the job of the AP poller.

Every command is run as an argument list, never through a shell.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from xml.sax.saxutils import escape

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)

COMMAND_TIMEOUT_S = 30
CONNECT_ATTEMPTS = 3
CONNECT_RETRY_S = 4

# Result kinds, mapped to translation keys "wifi.gen23.pre.auto.<kind>"
OK = "ok"
FAILED = "failed"
UNSUPPORTED = "unsupported"

# Open network, "manual" so Windows does not rejoin the robot's network by
# itself after the install (it would cut the computer off the internet).
_WINDOWS_PROFILE = """<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{name}</name>
    <SSIDConfig>
        <SSID>
            <name>{name}</name>
        </SSID>
    </SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>manual</connectionMode>
    <MSM>
        <security>
            <authEncryption>
                <authentication>open</authentication>
                <encryption>none</encryption>
                <useOneX>false</useOneX>
            </authEncryption>
        </security>
    </MSM>
</WLANProfile>
"""


def _run(cmd: list[str]) -> tuple[bool, str]:
    logger.debug("wifi connect: running %s", cmd)
    try:
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_S,
            errors="replace", check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("wifi connect: %s failed: %s", cmd[0], exc)
        return False, str(exc)
    out = (res.stdout + res.stderr).strip()
    logger.debug("wifi connect: rc=%d output=%s", res.returncode, out)
    return res.returncode == 0, out


def _connect_windows(ssid: str) -> tuple[str, str]:
    netsh = shutil.which("netsh")
    if netsh is None:
        return UNSUPPORTED, "netsh not found"
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "vacuula-robot-wifi.xml"
        profile.write_text(_WINDOWS_PROFILE.format(name=escape(ssid)), encoding="utf-8")
        ok, out = _run([netsh, "wlan", "add", "profile", f"filename={profile}", "user=current"])
        if not ok:
            return FAILED, out
    # Right after the robot opened its network Windows may not have it in
    # its scan list yet ("not available"), so try a few times.
    for attempt in range(CONNECT_ATTEMPTS):
        ok, out = _run([netsh, "wlan", "connect", f"name={ssid}", f"ssid={ssid}"])
        if ok:
            return OK, out
        if attempt + 1 < CONNECT_ATTEMPTS:
            time.sleep(CONNECT_RETRY_S)
    return FAILED, out


def _connect_linux(ssid: str) -> tuple[str, str]:
    nmcli = shutil.which("nmcli")
    if nmcli is None:
        return UNSUPPORTED, "nmcli (NetworkManager) not found"
    _run([nmcli, "device", "wifi", "rescan"])  # best effort, the AP may be new
    ok, out = _run([nmcli, "device", "wifi", "connect", ssid])
    return (OK if ok else FAILED), out


def _connect_macos(ssid: str) -> tuple[str, str]:
    networksetup = shutil.which("networksetup")
    if networksetup is None:
        return UNSUPPORTED, "networksetup not found"
    ok, out = _run([networksetup, "-listallhardwareports"])
    if not ok:
        return FAILED, out
    # "Hardware Port: Wi-Fi" is followed by "Device: en0"
    device = None
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if line.strip() in ("Hardware Port: Wi-Fi", "Hardware Port: AirPort") and i + 1 < len(lines):
            device = lines[i + 1].split(":", 1)[-1].strip()
            break
    if not device:
        return UNSUPPORTED, "no Wi-Fi device found"
    ok, out = _run([networksetup, "-setairportnetwork", device, ssid])
    # networksetup exits 0 even on failure but then prints an error
    if ok and ("Error" in out or "Could not" in out):
        ok = False
    return (OK if ok else FAILED), out


def connect_open_wifi(ssid: str) -> tuple[str, str]:
    """Join the open network ``ssid``. Returns (kind, detail), kind being
    OK, FAILED or UNSUPPORTED. Blocking: call it off the GUI thread."""
    if sys.platform == "win32":
        return _connect_windows(ssid)
    if sys.platform.startswith("linux"):
        return _connect_linux(ssid)
    if sys.platform == "darwin":
        return _connect_macos(ssid)  # untested
    return UNSUPPORTED, f"platform {sys.platform} not supported"


class WifiConnector(QObject):
    """Runs :func:`connect_open_wifi` on a worker thread."""

    finished = Signal(str, str)  # kind, detail
    _done = Signal(str, str)     # worker thread -> GUI thread

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._busy = False
        self._done.connect(self._on_done)

    def connect_to(self, ssid: str) -> bool:
        """Start connecting; False if an attempt is still running."""
        if self._busy:
            return False
        self._busy = True
        threading.Thread(
            target=lambda: self._done.emit(*connect_open_wifi(ssid)), daemon=True
        ).start()
        return True

    def _on_done(self, kind: str, detail: str) -> None:
        self._busy = False
        logger.info("wifi connect finished: %s (%s)", kind, detail)
        self.finished.emit(kind, detail)
