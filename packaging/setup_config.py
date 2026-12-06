import argparse
import json
import socket
import sys
from pathlib import Path

HOST = "127.0.0.1"
FIRST_PORT = 8765
LAST_PORT = 8800
DEFAULTS = {
    "min_submitted_date": "2000-01-01",
    "request_interval_seconds": 3,
    "pdf_interval_seconds": 15,
    "per_category_limit": 500,
    "categories": [],
    "night_start": "22:00",
    "night_end": "06:00",
    "tranche_minutes": 60,
    "server_host": HOST,
}


def port_is_free(port):
    sock = socket.socket()
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((HOST, port))
    except OSError:
        return False
    finally:
        sock.close()
    return True


def free_port():
    for port in range(FIRST_PORT, LAST_PORT):
        if port_is_free(port):
            return port
    raise SystemExit(f"niciun port liber intre {FIRST_PORT} si {LAST_PORT - 1}")


def create(config_path, pdf_root, db_path):
    data = {"pdf_root": str(pdf_root), "db_path": str(db_path), **DEFAULTS}
    data["server_port"] = free_port()
    Path(config_path).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def check(config_path, scraper_dir):
    sys.path.insert(0, str(scraper_dir))
    from arxivdl.config import load_config
    from arxivdl.pdfcheck import PdfCheck

    config = load_config(config_path)
    PdfCheck()
    print(config.server_port)


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create")
    make.add_argument("config")
    make.add_argument("pdf_root")
    make.add_argument("db_path")
    verify = commands.add_parser("check")
    verify.add_argument("config")
    verify.add_argument("scraper_dir")
    args = parser.parse_args(argv)
    if args.command == "create":
        create(args.config, args.pdf_root, args.db_path)
    else:
        check(args.config, args.scraper_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
