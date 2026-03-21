# *****09.03.2026*****
Editing Vocabulary Units Guide
To edit the vocabulary units, you need to modify the 
vocab_data.py
 file. This file contains a list of dictionaries, where each dictionary represents a unit.

Proposed Steps
Locate the file: Open 
vocab_data.py
.
Edit existing units: Find the unit you want to change (e.g., "family") and modify the words, definitions, or translations.
Add new units: Copy an existing unit block and paste it at the end of the UNITS list, ensuring the syntax (brackets, commas) remains correct.
Add new words: Add a new dictionary to the 
words
 list within a unit. Each word needs:
word
: The English word.
definition: A simple English definition.
example
: A sentence showing how to use the word.
translation: The Ukrainian translation.
mini_story: A short story (3-4 lines) to provide context.
Schema Example
python
{
    "word": "new_word",
    "definition": "definition in English",
    "example": "Example sentence.",
    "translation": "переклад",
    "mini_story": "Line 1\nLine 2\nLine 3",
}
Verification
After editing, you should:

Check Syntax: Run python -m py_compile vocab_data.py to ensure there are no syntax errors.
Restart Bot: Restart your 
bot.py
 to load the changes.
Check Commands: Use /units in the bot to see if your new unit appears.
# *****07.03.2026*****
Як тепер додавати уроки:
Створюй свої JSON-файли (наприклад, unit2.json) у цій папці data.
Запускай завантаження командою:
bash
python upload_to_sheets.py data/unit2.json B1

## Словниковий двигун (Vocabulary Engine)
- /learn <unit> — почати урок англійських слів для конкретної теми (юніту).
- /units — список усіх доступних тем для вивчення.
- /skills — переглянути ваші бали навичок та прогрес по кожній темі чи слову.
- /mistakes — відкрити "зошит помилок", де зібрані ваші неправильні відповіді.
- /mission — переглянути статус поточної щоденної місії (скільки слів вивчено та помилок виправлено).
## 📚 Курси (Course Commands)
- /courses — переглянути доступні рівні (A1, A2, B1, B2).
- /start_course <level> — почати курс обраного рівня (наприклад, /start_course A2).
- /continue — продовжити активний курс з того місця, де ви зупинилися.
- /restart — почати поточний урок курсу заново.
## 🔧 Інструменти для навчання (Learning Tools)
- /vocab <word> — вивчити конкретне слово: AI надасть переклад, приклад та додасть його до системи повторення.
- /review — переглянути слова, які прийшов час повторити сьогодні.
- /grade <word> <0-5> — оцінити, наскільки добре ви запам'ятали слово під час повторення (від 0 до 5).
- /grammar — отримати граматичні завдання для практики.
- /check <sentence> — перевірити ваше речення на наявність помилок.
- /talk — увійти в режим розмови з AI-вчителем на вільні теми.
- /plan — згенерувати тижневий план навчання на основі ваших успіхів та помилок.
- /today — ваші цілі на сьогодні та статистика активності.
- /progress — загальна статистика: ваш рівень, кількість помилок та вивчених слів.
Також бот розуміє голосові повідомлення: він перетворює їх на текст і дає відповідь (у режимі /talk він також може відповідати голосом).

# *****06.03.2026*****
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
