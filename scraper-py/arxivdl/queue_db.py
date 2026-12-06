import datetime
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from arxivdl.categories import CATEGORIES

DEFAULT_PDF_BYTES = 2_000_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    arxiv_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    published TEXT NOT NULL,
    updated TEXT NOT NULL,
    primary_category TEXT NOT NULL,
    categories TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'done', 'failed', 'skipped')),
    file_path TEXT,
    sha256 TEXT,
    size INTEGER,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    changed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS articles_primary_status
    ON articles (primary_category, status, published);
CREATE TABLE IF NOT EXISTS memberships (
    category TEXT NOT NULL,
    arxiv_id TEXT NOT NULL REFERENCES articles (arxiv_id),
    PRIMARY KEY (category, arxiv_id)
);
CREATE TABLE IF NOT EXISTS harvest (
    category TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    finished INTEGER NOT NULL,
    changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class QueueDB:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path), isolation_level=None, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.executescript(SCHEMA)

    def close(self):
        self.connection.close()

    @contextmanager
    def transaction(self):
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield self.connection
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise
        self.connection.execute("COMMIT")

    def _active_count(self, category):
        return self.connection.execute(
            "SELECT COUNT(*) FROM articles WHERE primary_category = ?"
            " AND status IN ('pending', 'done')",
            (category,),
        ).fetchone()[0]

    def _upsert(self, category, item, cap):
        row = self.connection.execute(
            "SELECT version, status FROM articles WHERE arxiv_id = ?", (item.arxiv_id,)
        ).fetchone()
        eligible = (
            item.primary_category == category
            and category in CATEGORIES
            and self._active_count(category) < cap
        )
        values = (
            item.version,
            item.title,
            item.published.isoformat(),
            item.updated.isoformat(),
            item.primary_category,
            " ".join(item.categories),
            _now(),
            item.arxiv_id,
        )
        if row is None:
            self.connection.execute(
                "INSERT INTO articles (version, title, published, updated,"
                " primary_category, categories, changed_at, arxiv_id, status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, "pending" if eligible else "skipped"),
            )
        else:
            if row["status"] != "done" and item.version > row["version"]:
                self.connection.execute(
                    "UPDATE articles SET version = ?, title = ?, published = ?,"
                    " updated = ?, primary_category = ?, categories = ?,"
                    " changed_at = ? WHERE arxiv_id = ?",
                    values,
                )
            if row["status"] == "skipped" and eligible:
                self._set_status(item.arxiv_id, "pending")
        for code in {category, *item.categories}:
            if code in CATEGORIES:
                self.connection.execute(
                    "INSERT OR IGNORE INTO memberships (category, arxiv_id) VALUES (?, ?)",
                    (code, item.arxiv_id),
                )

    def _set_status(self, arxiv_id, status, **fields):
        assignments = ", ".join(f"{name} = ?" for name in fields)
        extra = f", {assignments}" if assignments else ""
        self.connection.execute(
            f"UPDATE articles SET status = ?, changed_at = ?{extra} WHERE arxiv_id = ?",
            (status, _now(), *fields.values(), arxiv_id),
        )

    def record_page(self, category, entries, state, finished, cap):
        with self.transaction():
            for item in entries:
                self._upsert(category, item, cap)
            self.connection.execute(
                "INSERT INTO harvest (category, state, finished, changed_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT (category) DO UPDATE SET"
                " state = excluded.state, finished = excluded.finished,"
                " changed_at = excluded.changed_at",
                (category, json.dumps(state), int(finished), _now()),
            )

    def harvest_state(self, category):
        row = self.connection.execute(
            "SELECT state FROM harvest WHERE category = ?", (category,)
        ).fetchone()
        return None if row is None else json.loads(row["state"])

    def _harvest_finished(self, category):
        row = self.connection.execute(
            "SELECT finished FROM harvest WHERE category = ?", (category,)
        ).fetchone()
        return row is not None and bool(row["finished"])

    def needs_harvest(self, category, cap):
        if self._harvest_finished(category):
            return False
        return self._active_count(category) < cap

    def apply_cap(self, category, cap):
        with self.transaction():
            free = cap - self._active_count(category)
            if free <= 0:
                return 0
            rows = self.connection.execute(
                "SELECT arxiv_id FROM articles WHERE primary_category = ?"
                " AND status = 'skipped' ORDER BY published DESC, arxiv_id DESC LIMIT ?",
                (category, free),
            ).fetchall()
            for row in rows:
                self._set_status(row["arxiv_id"], "pending")
            return len(rows)

    def next_pending(self, categories):
        if not categories:
            return None
        marks = ", ".join("?" for _ in categories)
        return self.connection.execute(
            "SELECT a.* FROM articles a WHERE a.status = 'pending'"
            f" AND a.primary_category IN ({marks})"
            " ORDER BY (SELECT COUNT(*) FROM articles d"
            "   WHERE d.primary_category = a.primary_category AND d.status = 'done'),"
            " a.published DESC, a.arxiv_id DESC LIMIT 1",
            tuple(categories),
        ).fetchone()

    def mark_done(self, arxiv_id, file_path, sha256, size):
        with self.transaction():
            self._set_status(
                arxiv_id, "done", file_path=str(file_path), sha256=sha256, size=size, error=None
            )

    def mark_failed(self, arxiv_id, error):
        with self.transaction():
            self._set_status(arxiv_id, "failed", error=error)

    def bump_attempts(self, arxiv_id):
        with self.transaction():
            self.connection.execute(
                "UPDATE articles SET attempts = attempts + 1 WHERE arxiv_id = ?", (arxiv_id,)
            )
            return self.connection.execute(
                "SELECT attempts FROM articles WHERE arxiv_id = ?", (arxiv_id,)
            ).fetchone()[0]

    def retry_failed(self, cap):
        with self.transaction():
            categories = [
                row[0]
                for row in self.connection.execute(
                    "SELECT DISTINCT primary_category FROM articles WHERE status = 'failed'"
                )
            ]
            revived = 0
            for category in categories:
                free = cap - self._active_count(category)
                rows = self.connection.execute(
                    "SELECT arxiv_id FROM articles WHERE primary_category = ?"
                    " AND status = 'failed' ORDER BY published DESC, arxiv_id DESC",
                    (category,),
                ).fetchall()
                for index, row in enumerate(rows):
                    status = "pending" if index < free else "skipped"
                    self.connection.execute(
                        "UPDATE articles SET status = ?, attempts = 0, error = NULL,"
                        " changed_at = ? WHERE arxiv_id = ?",
                        (status, _now(), row["arxiv_id"]),
                    )
                    revived += status == "pending"
            return revived

    def categories_of(self, arxiv_id):
        rows = self.connection.execute(
            "SELECT category FROM memberships WHERE arxiv_id = ? ORDER BY category",
            (arxiv_id,),
        ).fetchall()
        return [row["category"] for row in rows]

    def index_rows(self, category):
        return self.connection.execute(
            "SELECT a.* FROM memberships m JOIN articles a ON a.arxiv_id = m.arxiv_id"
            " WHERE m.category = ? ORDER BY a.published DESC, a.arxiv_id DESC",
            (category,),
        ).fetchall()

    def category_stats(self, categories):
        stats = {}
        for category in categories:
            counts = dict(
                self.connection.execute(
                    "SELECT status, COUNT(*) FROM articles WHERE primary_category = ?"
                    " GROUP BY status",
                    (category,),
                ).fetchall()
            )
            stats[category] = {
                "done": counts.get("done", 0),
                "pending": counts.get("pending", 0),
                "failed": counts.get("failed", 0),
                "harvested": self._harvest_finished(category),
            }
        return stats

    def estimate(self, categories, cap, pdf_interval):
        remaining = 0
        for category, counts in self.category_stats(categories).items():
            if counts["harvested"]:
                remaining += counts["pending"]
            else:
                remaining += max(cap - counts["done"], counts["pending"])
        average = self.connection.execute(
            "SELECT AVG(size) FROM articles WHERE status = 'done' AND size > 0"
        ).fetchone()[0]
        per_pdf = int(average) if average else DEFAULT_PDF_BYTES
        return {
            "pdfs": remaining,
            "seconds": remaining * pdf_interval,
            "bytes": remaining * per_pdf,
        }

    def get_setting(self, key, default=None):
        row = self.connection.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return default if row is None else json.loads(row["value"])

    def update_setting(self, key, change, default=None):
        with self.transaction():
            row = self.connection.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            current = default if row is None else json.loads(row["value"])
            value, result = change(current)
            self.connection.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
            return result

    def set_setting(self, key, value):
        self.set_settings({key: value})

    def set_settings(self, values):
        with self.transaction():
            self.connection.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                [(key, json.dumps(value)) for key, value in values.items()],
            )
