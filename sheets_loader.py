import json
import os
import time
from pathlib import Path

import gspread
from oauth2client.service_account import ServiceAccountCredentials

from config import COURSE_CACHE_TTL_SECONDS, COURSE_SPREADSHEET_NAME
from logging_utils import get_logger


scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]

_LOG = get_logger(__name__)
_MEM_CACHE = {}
_CACHE_DIR = Path(".cache/courses")
_CACHE_DIR.mkdir(parents=True, exist_ok=True)

_REQUIRED_COLUMNS = [
    "lesson",
    "type",
    "question",
    "options",
    "answer",
    "explanation",
    "audio",
    "video",
    "images",
]


def _cache_path(level: str) -> Path:
    return _CACHE_DIR / f"{level.upper()}.json"


def _as_str(value) -> str:
    return "" if value is None else str(value).strip()


def _normalize_row(row: dict) -> dict:
    if not isinstance(row, dict):
        return {}
    normalized = {}
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for col in _REQUIRED_COLUMNS:
        normalized[col] = _as_str(lowered.get(col, ""))
    for key, value in lowered.items():
        if key not in normalized:
            normalized[key] = _as_str(value)
    return normalized


def _validate_row(level: str, row: dict, index: int) -> tuple[bool, str]:
    if not row:
        return False, "empty row"

    lesson_raw = row.get("lesson", "")
    try:
        lesson = int(str(lesson_raw).strip())
        if lesson <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return False, f"invalid lesson '{lesson_raw}'"

    task_type = row.get("type", "").strip().lower()
    question = row.get("question", "").strip()
    if not task_type:
        return False, "missing task type"
    if not question:
        return False, "missing question"

    row["lesson"] = str(lesson)
    row["type"] = task_type
    if len(question) > 1000:
        return False, "question too long"
    return True, ""


def _sanitize_rows(level: str, rows: list[dict], source: str) -> list[dict]:
    valid = []
    for idx, raw in enumerate(rows):
        row = _normalize_row(raw)
        ok, reason = _validate_row(level, row, idx)
        if ok:
            valid.append(row)
        else:
            _LOG.warning(
                "course_row_dropped level=%s source=%s row=%s reason=%s",
                level,
                source,
                idx + 1,
                reason,
            )
    return valid


def _load_from_sheets(level: str):
    creds_path = "credentials.json"
    if not os.path.exists(creds_path):
        raise FileNotFoundError(f"{creds_path} not found.")

    creds = ServiceAccountCredentials.from_json_keyfile_name(creds_path, scope)
    client = gspread.authorize(creds)
    sheet = client.open(COURSE_SPREADSHEET_NAME)
    worksheet = sheet.worksheet(level)
    rows = worksheet.get_all_records()
    return _sanitize_rows(level, rows, "sheets")


def _save_disk_cache(level: str, rows):
    payload = {"cached_at": int(time.time()), "rows": rows}
    _cache_path(level).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_disk_cache(level: str):
    path = _cache_path(level)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        _LOG.exception("course_cache_read_failed level=%s", level)
        return []
    rows = payload.get("rows", [])
    if not isinstance(rows, list):
        return []
    return _sanitize_rows(level, rows, "cache")


def load_course(level: str, use_cache: bool = True):
    level = level.upper().strip()
    now = int(time.time())

    if use_cache and level in _MEM_CACHE:
        if now - _MEM_CACHE[level]["cached_at"] <= COURSE_CACHE_TTL_SECONDS:
            return _MEM_CACHE[level]["rows"]

    try:
        rows = _load_from_sheets(level)
        _MEM_CACHE[level] = {"cached_at": now, "rows": rows}
        _save_disk_cache(level, rows)
        return rows
    except Exception:
        _LOG.exception("course_load_failed level=%s", level)
        fallback = _load_disk_cache(level)
        if fallback:
            _MEM_CACHE[level] = {"cached_at": now, "rows": fallback}
        return fallback


def _validate_append_rows(rows: list[list]) -> list[list]:
    if not isinstance(rows, list):
        raise TypeError("rows must be a list of row lists")

    validated = []
    for idx, row in enumerate(rows):
        if not isinstance(row, (list, tuple)):
            raise ValueError(f"row {idx + 1} must be a list")
        if len(row) < len(_REQUIRED_COLUMNS):
            raise ValueError(
                f"row {idx + 1} must contain at least {len(_REQUIRED_COLUMNS)} columns: {', '.join(_REQUIRED_COLUMNS)}"
            )
        clean = [_as_str(v) for v in row[: len(_REQUIRED_COLUMNS)]]

        try:
            lesson = int(clean[0])
            if lesson <= 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"row {idx + 1} has invalid lesson '{clean[0]}'") from None
        if not clean[1]:
            raise ValueError(f"row {idx + 1} has empty type")
        if not clean[2]:
            raise ValueError(f"row {idx + 1} has empty question")

        validated.append(clean)
    return validated


def append_rows_to_sheet(level: str, rows: list[list]):
    """Appends multiple validated rows to the specified level worksheet in Google Sheets."""
    level = level.upper().strip()
    clean_rows = _validate_append_rows(rows)

    creds_path = "credentials.json"
    if not os.path.exists(creds_path):
        raise FileNotFoundError(f"{creds_path} not found.")

    creds = ServiceAccountCredentials.from_json_keyfile_name(creds_path, scope)
    client = gspread.authorize(creds)
    sheet = client.open(COURSE_SPREADSHEET_NAME)

    try:
        worksheet = sheet.worksheet(level)
    except gspread.WorksheetNotFound:
        worksheet = sheet.add_worksheet(title=level, rows="100", cols="20")
        worksheet.append_row(_REQUIRED_COLUMNS)

    worksheet.append_rows(clean_rows)
    if level in _MEM_CACHE:
        del _MEM_CACHE[level]
    _cache_path(level).unlink(missing_ok=True)
