import json
import os
import sys

from logging_utils import setup_logging
from sheets_loader import append_rows_to_sheet


REQUIRED_KEYS = ["unit", "exercise_type", "question"]


def _validate_payload(data) -> list[dict]:
    if not isinstance(data, list):
        raise ValueError("JSON root must be a list of exercise objects.")

    validated = []
    for idx, raw in enumerate(data):
        if not isinstance(raw, dict):
            raise ValueError(f"Item {idx + 1} must be an object.")

        missing = [key for key in REQUIRED_KEYS if str(raw.get(key, "")).strip() == ""]
        if missing:
            raise ValueError(f"Item {idx + 1} missing required fields: {', '.join(missing)}")

        options = raw.get("options", "")
        if options and not isinstance(options, (list, str)):
            raise ValueError(f"Item {idx + 1}: options must be a list or string.")

        validated.append(raw)
    return validated


def upload_json(file_path, level=None):
    """
    Uploads course lessons from a JSON file to Google Sheets.
    Expected JSON format:
    [
      {
        "unit": "1",
        "exercise_type": "qa",
        "question": "How are you?",
        "answer": "I am fine",
        "options": ["Fine", "Sad"],
        "media": "audio.mp3"
      }
    ]
    """
    if not os.path.exists(file_path):
        print(f"Error: {file_path} not found.")
        return

    if not level:
        level = "A1"
        print(f"No level provided, defaulting to {level}")

    try:
        with open(file_path, "r", encoding="utf-8") as file_obj:
            data = json.load(file_obj)
    except json.JSONDecodeError as exc:
        print(f"Error: invalid JSON - {exc}")
        return

    try:
        validated_items = _validate_payload(data)
    except ValueError as exc:
        print(f"Error: {exc}")
        return

    rows_to_append = []
    for ex in validated_items:
        lesson = str(ex.get("unit", "1")).strip()
        task_type = str(ex.get("exercise_type", "qa")).strip().lower()
        question = str(ex.get("question", "")).strip()
        options_value = ex.get("options", [])
        if isinstance(options_value, list):
            options = ",".join(str(item).strip() for item in options_value if str(item).strip())
        else:
            options = str(options_value).strip()
        answer = str(ex.get("answer", "")).strip()
        explanation = str(ex.get("explanation", "")).strip()

        media = str(ex.get("media", "")).strip()
        audio, video, images = "", "", ""
        if media:
            media_lower = media.lower()
            if any(media_lower.endswith(ext) for ext in [".mp3", ".wav", ".aac", ".ogg"]):
                audio = media
            elif any(media_lower.endswith(ext) for ext in [".mp4", ".mov", ".avi"]):
                video = media
            elif any(media_lower.endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp"]):
                images = media

        rows_to_append.append([lesson, task_type, question, options, answer, explanation, audio, video, images])

    print(f"Uploading {len(rows_to_append)} rows to worksheet '{level}'...")
    try:
        append_rows_to_sheet(level, rows_to_append)
        print("Success: Successfully uploaded to Google Sheets.")
    except Exception as exc:
        print(f"Error: Failed to upload: {exc}")


if __name__ == "__main__":
    setup_logging()
    if len(sys.argv) < 2:
        print("Usage: python upload_to_sheets.py <your_file.json> [level]")
    else:
        json_file = sys.argv[1]
        target_level = sys.argv[2] if len(sys.argv) > 2 else "A1"
        upload_json(json_file, target_level)
