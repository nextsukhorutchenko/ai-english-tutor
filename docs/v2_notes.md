# AI English Tutor v2 Notes

## Security
- Bot token is no longer hardcoded.
- Set environment variable before запуск:
  - PowerShell: `$env:TELEGRAM_BOT_TOKEN="YOUR_TOKEN"`

## New core architecture
- SQLite learner state (`tutor.db`) replaces JSON-only runtime state.
- Structured attempt logging and mastery tracking per objective.
- Adaptive spaced repetition (SM-2 style) for vocabulary.
- Idempotent course RAG rebuild per level.
- Cached Google Sheets loader with local disk fallback.

## New/updated commands
- `/today` daily mission.
- `/review` shows due cards with intervals.
- `/grade <word> <0-5>` updates spaced repetition quality.
- `/check <sentence>` now returns structured error feedback.

## Voice and pronunciation
- Whisper is lazy-loaded (faster startup).
- `pronunciation` task type is supported in course flow with score output.

## Migration
- Legacy `progress.json` and `users.json` are auto-migrated to SQLite on first run.
