import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from phonetics import fetch_phonetic
from vocab_data import UNITS


_WORD_LINE_RE = re.compile(r'(?P<indent>\s*)"word": "(?P<word>[^"]+)",\r?\n(?!\s*"phonetic":)')


def _safe_console(text: str) -> str:
    return str(text).encode("ascii", "backslashreplace").decode("ascii")


def _collect_missing_words() -> list[str]:
    words: list[str] = []
    seen: set[str] = set()
    for unit in UNITS:
        for word_data in unit.get("words", []):
            word = str(word_data.get("word", "")).strip()
            if not word:
                continue
            if str(word_data.get("phonetic", "")).strip():
                continue
            low = word.lower()
            if low in seen:
                continue
            seen.add(low)
            words.append(word)
    return words


def _update_source_text(source: str, mapping: dict[str, str]) -> tuple[str, int]:
    added = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal added
        indent = match.group("indent")
        word = match.group("word")
        phonetic = mapping.get(word.lower(), "")
        if not phonetic:
            return match.group(0)
        added += 1
        line = f'{indent}"word": "{word}",\n{indent}"phonetic": "{phonetic}",\n'
        return line

    updated = _WORD_LINE_RE.sub(repl, source)
    return updated, added


def _fetch_with_retry(word: str, timeout: float, retries: int, retry_delay: float) -> str | None:
    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        phonetic = fetch_phonetic(word, timeout_seconds=timeout)
        if phonetic:
            return phonetic
        if attempt + 1 < attempts and retry_delay > 0:
            time.sleep(retry_delay * (attempt + 1))
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Autofill missing phonetic fields in vocab_data.py")
    parser.add_argument("--file", default=str(ROOT / "vocab_data.py"), help="Path to vocab_data.py")
    parser.add_argument("--dry-run", action="store_true", help="Only print summary")
    parser.add_argument("--timeout", type=float, default=8.0, help="Dictionary API timeout (seconds)")
    parser.add_argument("--delay", type=float, default=0.15, help="Delay between words (seconds)")
    parser.add_argument("--retries", type=int, default=2, help="Extra retry attempts per word")
    parser.add_argument("--retry-delay", type=float, default=0.5, help="Base retry delay (seconds)")
    args = parser.parse_args()

    missing_words = _collect_missing_words()
    if not missing_words:
        print("No missing phonetic fields found.")
        return 0

    print(f"Missing words: {len(missing_words)}")
    phonetic_map: dict[str, str] = {}
    unresolved: list[str] = []

    for idx, word in enumerate(missing_words):
        if idx > 0 and args.delay > 0:
            time.sleep(args.delay)

        phonetic = _fetch_with_retry(
            word=word,
            timeout=args.timeout,
            retries=args.retries,
            retry_delay=args.retry_delay,
        )
        if phonetic:
            phonetic_map[word.lower()] = phonetic
            print(_safe_console(f"OK: {word} -> {phonetic}"))
        else:
            unresolved.append(word)
            print(_safe_console(f"MISS: {word}"))

    source_path = Path(args.file)
    source_text = source_path.read_text(encoding="utf-8")
    updated_text, added = _update_source_text(source_text, phonetic_map)

    print(f"Phonetics found: {len(phonetic_map)}")
    print(f"Phonetics added to file: {added}")
    if unresolved:
        print("Unresolved words:")
        for word in unresolved:
            print(_safe_console(f"- {word}"))

    if args.dry_run:
        return 0

    if added > 0 and updated_text != source_text:
        source_path.write_text(updated_text, encoding="utf-8")
        print(f"Updated: {source_path}")
    else:
        print("No file changes.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
