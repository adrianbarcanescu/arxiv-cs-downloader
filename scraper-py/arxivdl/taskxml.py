import datetime
from xml.sax.saxutils import escape

TASK_NAME = "arxiv-cs-downloader"

TEMPLATE = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>arxiv-cs-downloader: rulare de noapte</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>{limit}</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>{arguments}</Arguments>
      <WorkingDirectory>{workdir}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def night_hours(start, end):
    minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    return (minutes % (24 * 60)) / 60


def _duration(hours):
    total = round(hours * 60)
    whole, minutes = divmod(total, 60)
    return f"PT{whole}H{minutes}M" if minutes else f"PT{whole}H"


def build_task_xml(pythonw, config_path, workdir, night_start, night_end, start_date):
    start = datetime.datetime.combine(start_date, night_start).isoformat(timespec="seconds")
    arguments = (
        "-m arxivdl serve --exit-at-night-end --no-browser"
        f' --config "{config_path}"'
    )
    return TEMPLATE.format(
        start=start,
        limit=_duration(night_hours(night_start, night_end) + 1),
        command=escape(str(pythonw)),
        arguments=escape(arguments),
        workdir=escape(str(workdir)),
    )


def write_task_xml(path, text):
    with open(path, "w", encoding="utf-16", newline="\r\n") as handle:
        handle.write(text)
