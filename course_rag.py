import hashlib
import re

from langchain_community.vectorstores import Chroma

try:
    from langchain_huggingface import HuggingFaceEmbeddings
except Exception:  # pragma: no cover - fallback for older environments
    from langchain_community.embeddings import HuggingFaceEmbeddings


db = None

_TOKEN_RE = re.compile(r"\w+")


def _doc_id(level: str, row: dict) -> str:
    base = "|".join(
        [
            str(level),
            str(row.get("lesson", "")),
            str(row.get("type", "")),
            str(row.get("question", "")),
        ]
    )
    return hashlib.md5(base.encode("utf-8")).hexdigest()


def _get_db():
    global db
    if db is None:
        embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
        db = Chroma(
            persist_directory="./course_memory",
            embedding_function=embeddings,
        )
    return db


def _doc_text(row: dict) -> str:
    return (
        f"Lesson: {row.get('lesson', '')}\n"
        f"Type: {row.get('type', '')}\n"
        f"Question: {row.get('question', '')}\n"
        f"Answer: {row.get('answer', '')}\n"
        f"Explanation: {row.get('explanation', '')}\n"
        f"Audio: {row.get('audio', '')}\n"
        f"Video: {row.get('video', '')}\n"
        f"Image: {row.get('images', '')}\n"
    )


def add_course_row(level: str, row: dict):
    store = _get_db()
    doc_id = _doc_id(level, row)
    metadata = {
        "level": level,
        "lesson": str(row.get("lesson", "")),
        "type": str(row.get("type", "")),
        "objective_id": str(row.get("objective_id", "")),
    }
    try:
        store.delete(ids=[doc_id])
    except Exception:
        pass
    store.add_texts([_doc_text(row)], metadatas=[metadata], ids=[doc_id])


def reindex_course(level: str, rows: list[dict]):
    level = level.upper().strip()
    store = _get_db()
    try:
        store.delete(where={"level": level})
    except Exception:
        pass
    for row in rows:
        add_course_row(level, row)


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def query_course(query, k=3, level=None, lesson=None, task_type=None):
    store = _get_db()
    where = {}
    if level:
        where["level"] = str(level).upper()
    if lesson is not None:
        where["lesson"] = str(lesson)
    if task_type:
        where["type"] = str(task_type).lower()
    if not where:
        where = None

    raw_docs = store.similarity_search(query, k=max(8, k * 4), filter=where)
    q_tokens = _tokenize(query)

    scored = []
    for idx, doc in enumerate(raw_docs):
        d_tokens = _tokenize(doc.page_content)
        overlap = len(q_tokens & d_tokens) / max(1, len(q_tokens | d_tokens))
        semantic_prior = 1.0 - (idx / max(1, len(raw_docs)))
        final = 0.75 * semantic_prior + 0.25 * overlap
        scored.append((final, doc))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [d for _, d in scored[:k]]
