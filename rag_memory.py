import hashlib

from langchain_community.vectorstores import Chroma

try:
    from langchain_huggingface import HuggingFaceEmbeddings
except Exception:  # pragma: no cover - fallback for older environments
    from langchain_community.embeddings import HuggingFaceEmbeddings

from storage import get_conn, init_db, utc_now_iso


init_db()
db = None


def get_vector_db():
    global db
    if db is None:
        embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
        db = Chroma(
            persist_directory="./vector_memory",
            embedding_function=embeddings,
        )
    return db


def save_word(user_id, word, translation):
    uid = str(user_id)
    w = (word or "").strip().lower()
    t = (translation or "").strip()
    text = f"User: {uid} | Word: {w} | Translation: {t}"

    # Vector memory for semantic lookup (idempotent upsert-like behavior).
    doc_id = hashlib.md5(f"{uid}:{w}".encode("utf-8")).hexdigest()
    store = get_vector_db()
    try:
        store.delete(ids=[doc_id])
    except Exception:
        pass
    store.add_texts([text], metadatas=[{"user_id": uid, "word": w}], ids=[doc_id])

    # Structured memory for reporting and deterministic lookups.
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO word_memory(user_id, word, translation, added_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, word) DO UPDATE SET
                translation = excluded.translation,
                added_at = excluded.added_at
            """,
            (uid, w, t, utc_now_iso()),
        )
        conn.commit()


def search_words(user_id, query, k=3):
    uid = str(user_id)
    return get_vector_db().similarity_search(
        f"User: {uid} {query}",
        k=k,
        filter={"user_id": uid},
    )
