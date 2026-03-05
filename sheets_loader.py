import json
import os
import time
from pathlib import Path

import gspread
from oauth2client.service_account import ServiceAccountCredentials

from config import COURSE_CACHE_TTL_SECONDS, COURSE_SPREADSHEET_NAME


scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]

_MEM_CACHE = {}
_CACHE_DIR = Path(".cache/courses")
_CACHE_DIR.mkdir(parents=True, exist_ok=True)

_REQUIRED_COLUMNS = [
    "lesson",
    "type",
    "question",
    "answer",
    "explanation",
    "audio",
    "video",
    "images",
]


def _cache_path(level: str) -> Path:
    return _CACHE_DIR / f"{level.upper()}.json"


def _normalize_row(row: dict) -> dict:
    normalized = {}
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for col in _REQUIRED_COLUMNS:
        normalized[col] = lowered.get(col, "")
    for key, value in lowered.items():
        if key not in normalized:
            normalized[key] = value
    return normalized


def _load_from_sheets(level: str):
    creds_path = "credentials.json"
    if not os.path.exists(creds_path):
        print(f"Error: {creds_path} not found.")
        return []

    creds = ServiceAccountCredentials.from_json_keyfile_name(creds_path, scope)
    client = gspread.authorize(creds)
    sheet = client.open(COURSE_SPREADSHEET_NAME)
    worksheet = sheet.worksheet(level)
    rows = worksheet.get_all_records()
    return [_normalize_row(r) for r in rows]


def _save_disk_cache(level: str, rows):
    payload = {"cached_at": int(time.time()), "rows": rows}
    _cache_path(level).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_disk_cache(level: str):
    path = _cache_path(level)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload.get("rows", [])
    except Exception:
        return []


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
    except Exception as e:
        print(f"Failed to load course {level}: {e}")
        fallback = _load_disk_cache(level)
        if fallback:
            _MEM_CACHE[level] = {"cached_at": now, "rows": fallback}
        return fallback
