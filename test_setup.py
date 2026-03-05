import subprocess

from config import OLLAMA_MODEL
from rag_memory import get_vector_db
from storage import init_db
from voice import get_model


def test_setup():
    print("Testing Ollama...")
    try:
        res = subprocess.run(["ollama", "list"], capture_output=True, text=True)
        print("Ollama list output:", res.stdout)
        if OLLAMA_MODEL not in res.stdout:
            print(f"Warning: {OLLAMA_MODEL} is not found. Run: ollama pull {OLLAMA_MODEL}")
        else:
            print(f"Ollama with {OLLAMA_MODEL} is ready.")
    except Exception as e:
        print("Failed to run ollama:", e)

    print("\nTesting Whisper model loading...")
    if get_model():
        print("Whisper model loaded.")
    else:
        print("Failed to load Whisper model.")

    print("\nTesting SQLite DB initialization...")
    try:
        init_db()
        print("SQLite DB ready.")
    except Exception as e:
        print("SQLite init failed:", e)

    print("\nTesting ChromaDB...")
    try:
        db = get_vector_db()
        print("ChromaDB collection:", db._collection.name)
        print("Setup test complete.")
    except Exception as e:
        print("ChromaDB test failed:", e)


if __name__ == "__main__":
    test_setup()
