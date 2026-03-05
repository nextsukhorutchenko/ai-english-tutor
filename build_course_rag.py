import sys

from course_loader import _normalize_task
from course_rag import reindex_course
from sheets_loader import load_course


def build(level):
    level = level.upper().strip()
    print(f"Fetching course: {level}...")
    rows = load_course(level, use_cache=False)

    if not rows:
        print("No data found or failed to load. Check credentials and sheet content.")
        return

    normalized = [_normalize_task(level, row, i) for i, row in enumerate(rows)]
    reindex_course(level, normalized)
    print(f"Course {level} indexed successfully in vector DB (idempotent rebuild).")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        build(sys.argv[1])
    else:
        build("A1")
