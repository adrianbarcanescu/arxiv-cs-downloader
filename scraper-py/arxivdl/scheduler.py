import datetime
import os
import subprocess
from typing import NamedTuple

TRANCHE_KEY = "tranche"
CONTINUOUS_KEY = "continuous"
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
    continuous: bool = False


def in_night(moment, start, end):
    if start <= end:
        return start <= moment < end
    return moment >= start or moment < end


def _night_end_after(now, start, end):
    end_today = datetime.datetime.combine(now.date(), end)
    if start > end and now.time() >= start:
        return end_today + datetime.timedelta(days=1)
    return end_today


def _night_start_after(now, start):
    start_today = datetime.datetime.combine(now.date(), start)
    if start_today <= now:
        start_today += datetime.timedelta(days=1)
    return start_today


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

    def _update(self, change):
        def apply(stored):
            tranche = {**IDLE_TRANCHE, **(stored or {})}
            return change(tranche)

        return self.queue.update_setting(TRANCHE_KEY, apply, {})

    def tranche(self):
        return {**IDLE_TRANCHE, **self.queue.get_setting(TRANCHE_KEY, {})}

    def decide(self, now):
        if in_night(now.time(), self.night_start, self.night_end):
            self._update(lambda tranche: (dict(IDLE_TRANCHE), None))
            end = _night_end_after(now, self.night_start, self.night_end)
            remaining = end.astimezone() - now.astimezone()
            return Decision("night", True, remaining.total_seconds(), False)

        if self.is_continuous():
            start = _night_start_after(now, self.night_start)
            remaining = start.astimezone() - now.astimezone()
            return Decision("day", True, remaining.total_seconds(), False, True)

        def day(tranche):
            if tranche["active"]:
                remaining = self.tranche_seconds - tranche["used_seconds"]
                if remaining > 0:
                    return tranche, Decision("day", True, remaining, False)
                tranche.update(active=False, awaiting_approval=True)
            return tranche, Decision("day", False, 0.0, tranche["awaiting_approval"])

        decision = self._update(day)
        if decision.awaiting_approval and not self.tranche()["notified"]:
            sent = self.notify(
                "arxiv-cs-downloader",
                "Tranșa de descărcare s-a încheiat. Aprobă încă o oră în aplicație.",
            )
            if sent:
                self._update(lambda tranche: ({**tranche, "notified": True}, None))
        return decision

    def is_continuous(self):
        return bool(self.queue.get_setting(CONTINUOUS_KEY, False))

    def start_continuous(self):
        self.queue.set_settings({CONTINUOUS_KEY: True, TRANCHE_KEY: dict(IDLE_TRANCHE)})

    def approve(self):
        self._update(lambda tranche: ({**IDLE_TRANCHE, "active": True}, None))

    def pause(self):
        self.queue.set_settings({CONTINUOUS_KEY: False, TRANCHE_KEY: dict(IDLE_TRANCHE)})

    def account(self, seconds):
        def add(tranche):
            if tranche["active"]:
                tranche["used_seconds"] = tranche["used_seconds"] + max(0.0, seconds)
            return tranche, None

        self._update(add)
