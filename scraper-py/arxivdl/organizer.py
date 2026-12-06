import csv
import os
import re
from pathlib import Path

from arxivdl.categories import CATEGORIES

MAX_PATH_CHARS = 259
PART_SUFFIX = ".part"
INDEX_NAME = "index.csv"
INDEX_COLUMNS = (
    "arxiv_id",
    "version",
    "title",
    "published",
    "primary_category",
    "status",
    "file",
)
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class OrganizerError(RuntimeError):
    pass


def category_folder(pdf_root, category):
    folder = Path(pdf_root) / CATEGORIES[category]
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _clean_title(title):
    return " ".join(INVALID_CHARS.sub(" ", title).split()).rstrip(" .")


def pdf_path(folder, arxiv_id, version, title):
    folder = Path(folder)
    stem = f"{arxiv_id.replace('/', '_')}v{version}"
    base_length = len(str(folder / f"{stem}.pdf")) + len(PART_SUFFIX)
    if base_length > MAX_PATH_CHARS:
        raise OrganizerError(f"cale prea lunga pentru {arxiv_id}: {folder}")
    title = _clean_title(title)
    room = MAX_PATH_CHARS - base_length - len(" - ")
    if title and room > 0:
        title = title[:room].rstrip(" .")
        if title:
            stem = f"{stem} - {title}"
    return folder / f"{stem}.pdf"


def write_index(queue, pdf_root, category):
    pdf_root = Path(pdf_root)
    folder = category_folder(pdf_root, category)
    target = folder / INDEX_NAME
    temporary = folder / (INDEX_NAME + ".tmp")
    with open(temporary, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(INDEX_COLUMNS)
        for row in queue.index_rows(category):
            file_value = ""
            if row["status"] == "done" and row["file_path"]:
                file_path = Path(row["file_path"])
                try:
                    file_value = str(file_path.relative_to(pdf_root))
                except ValueError:
                    file_value = str(file_path)
            writer.writerow(
                (
                    row["arxiv_id"],
                    row["version"],
                    row["title"],
                    row["published"],
                    row["primary_category"],
                    row["status"],
                    file_value,
                )
            )
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, target)
    return target


def cleanup_parts(pdf_root):
    removed = 0
    for path in Path(pdf_root).rglob("*" + PART_SUFFIX):
        if path.is_file():
            path.unlink()
            removed += 1
    return removed
