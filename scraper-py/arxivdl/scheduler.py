import datetime
import os
import subprocess
from typing import NamedTuple

TRANCHE_KEY = "tranche"
IDLE_TRANCHE = {
    "active": False,
    "used_seconds": 0.0,
    "awaiting_approval": False,
    "notified": False,
}
NOTIFY_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms;"
    "Add-Type -AssemblyName System.Drawing;"
    "$n = New-Object System.Windows.Forms.NotifyIcon;"
    "$n.Icon = [System.Drawing.SystemIcons]::Information;"
    "$n.BalloonTipTitle = $env:ARXIVDL_TITLE;"
    "$n.BalloonTipText = $env:ARXIVDL_MESSAGE;"
    "$n.Visible = $true;"
    "$n.ShowBalloonTip(15000);"
    "Start-Sleep -Seconds 15;"
    "$n.Dispose()"
)


class Decision(NamedTuple):
    mode: str
    allowed: bool
    remaining_seconds: float
    awaiting_approval: bool


def in_night(moment, start, end):
    if start <= end:
        return start <= moment < end
    return moment >= start or moment < end


def _night_end_after(now, start, end):
    end_today = datetime.datetime.combine(now.date(), end)
    if start > end and now.time() >= start:
        return end_today + datetime.timedelta(days=1)
    return end_today


def notification_command(title, message):
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    powershell = os.path.join(
        system_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )
    env = dict(os.environ, ARXIVDL_TITLE=title, ARXIVDL_MESSAGE=message)
    command = [
        powershell,
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-Command",
        NOTIFY_SCRIPT,
    ]
    return command, env


def windows_notify(title, message):
    command, env = notification_command(title, message)
    try:
        subprocess.Popen(
            command,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True


class Scheduler:
    def __init__(self, queue, night_start, night_end, tranche_minutes, notify=windows_notify):
        self.queue = queue
        self.night_start = night_start
        self.night_end = night_end
        self.tranche_seconds = tranche_minutes * 60
        self.notify = notify

    def _load(self):
        return {**IDLE_TRANCHE, **self.queue.get_setting(TRANCHE_KEY, {})}

    def _save(self, tranche):
        self.queue.set_setting(TRANCHE_KEY, tranche)

    def tranche(self):
        return self._load()

    def decide(self, now):
        tranche = self._load()
        if in_night(now.time(), self.night_start, self.night_end):
            if tranche["active"] or tranche["awaiting_approval"]:
                self._save(dict(IDLE_TRANCHE))
            remaining = (_night_end_after(now, self.night_start, self.night_end) - now)
            return Decision("night", True, remaining.total_seconds(), False)

        if tranche["active"]:
            remaining = self.tranche_seconds - tranche["used_seconds"]
            if remaining > 0:
                return Decision("day", True, remaining, False)
            tranche.update(active=False, awaiting_approval=True)
            self._save(tranche)

        if tranche["awaiting_approval"] and not tranche["notified"]:
            self.notify(
                "arxiv-cs-downloader",
                "Tranșa de descărcare s-a încheiat. Aprobă încă o oră în aplicație.",
            )
            tranche["notified"] = True
            self._save(tranche)
        return Decision("day", False, 0.0, tranche["awaiting_approval"])

    def approve(self):
        self._save({**IDLE_TRANCHE, "active": True})

    def pause(self):
        self._save(dict(IDLE_TRANCHE))

    def account(self, seconds):
        tranche = self._load()
        if not tranche["active"]:
            return
        tranche["used_seconds"] = tranche["used_seconds"] + max(0.0, seconds)
        self._save(tranche)
