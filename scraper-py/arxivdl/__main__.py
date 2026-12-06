import argparse
import datetime
import logging
import sys
from pathlib import Path

from arxivdl.app import DEFAULT_CONFIG, PROJECT_ROOT, App
from arxivdl.config import ConfigError, load_config
from arxivdl.lock import AlreadyRunning
from arxivdl.taskxml import build_task_xml, write_task_xml


def setup_logging(config):
    log_path = Path(config.db_path).parent / "arxivdl.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )


def command_task_xml(args):
    config = load_config(args.config)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    text = build_task_xml(
        pythonw,
        Path(args.config).resolve(),
        PROJECT_ROOT / "scraper-py",
        config.night_start,
        config.night_end,
        datetime.date.today(),
    )
    output = Path(args.output) if args.output else Path(config.db_path).parent / "arxivdl-task.xml"
    output.parent.mkdir(parents=True, exist_ok=True)
    write_task_xml(output, text)
    print(output)
    return 0


def command_run(args):
    app = App(args.config, exit_at_night_end=args.exit_at_night_end)
    setup_logging(app.config)
    app.start()
    try:
        app.finished.wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
    if app.error:
        print(f"worker oprit: {app.error}", file=sys.stderr)
        return 1
    return 0


def command_serve(args):
    from arxivdl.server import serve

    app = App(args.config, exit_at_night_end=args.exit_at_night_end)
    setup_logging(app.config)
    return serve(app, open_browser=not args.no_browser)


def parser():
    root = argparse.ArgumentParser(prog="arxivdl")
    commands = root.add_subparsers(dest="command", required=True)

    for name, handler, help_text in (
        ("serve", command_serve, "worker + server local + UI"),
        ("run", command_run, "doar worker, fara UI"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--config", default=str(DEFAULT_CONFIG))
        sub.add_argument("--exit-at-night-end", action="store_true")
        if name == "serve":
            sub.add_argument("--no-browser", action="store_true")
        sub.set_defaults(handler=handler)

    task = commands.add_parser("task-xml", help="XML pentru schtasks /create /xml")
    task.add_argument("--config", default=str(DEFAULT_CONFIG))
    task.add_argument("--output")
    task.set_defaults(handler=command_task_xml)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.handler(args)
    except ConfigError as exc:
        print(f"config.json invalid: {exc}", file=sys.stderr)
        return 2
    except AlreadyRunning as exc:
        print(str(exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
