# 🎓 AI English Tutor — Telegram Bot

An AI-powered English tutor that runs as a Telegram bot. It offers structured courses, vocabulary learning with spaced repetition (SRS), grammar practice, pronunciation scoring, and free conversation mode — all powered by a local LLM via Ollama.

## ✨ Features

- **Structured courses** loaded from Google Sheets (levels A1 → B2)
- **Spaced repetition** (SM-2 algorithm) for vocabulary
- **Voice messages** — speech-to-text (Whisper) + text-to-speech (Edge TTS)
- **Pronunciation scoring** with word-level feedback
- **RAG-enhanced feedback** using ChromaDB course context
- **LangGraph agent pipeline** for intent routing and response generation
- **Progress tracking** with mastery metrics and daily missions

## 🛠 Tech Stack

| Component | Technology |
|-----------|------------|
| LLM | Ollama (qwen2.5:7b) |
| Agent framework | LangChain + LangGraph |
| Vector store | ChromaDB |
| STT | faster-whisper |
| TTS | edge-tts |
| Bot | python-telegram-bot |
| Course data | Google Sheets (gspread) |

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com/) installed and running
- Telegram bot token from [@BotFather](https://t.me/BotFather)
- Google Sheets API credentials (`credentials.json`)

### Installation

```bash
# Clone the repo
git clone https://github.com/<your-username>/ai-english-tutor.git
cd ai-english-tutor

# Create virtual environment
python -m venv venv
source venv/bin/activate   # Linux/Mac
venv\Scripts\activate      # Windows

# Install dependencies
pip install -r requirements.txt

# Pull the Ollama model
ollama pull qwen2.5:7b
```

### Configuration

```bash
# Copy the template and fill in your values
cp .env.example .env
```

Place your Google Sheets `credentials.json` in the project root.

### Run

```bash
python bot.py
```

### Autofill IPA Phonetics (Dictionary API)

```bash
python scripts/fill_phonetics.py
```

Use `--dry-run` to preview without writing:

```bash
python scripts/fill_phonetics.py --dry-run
```
## 🤖 Bot Commands

| Command | Description |
|---------|-------------|
| `/start` | Show help |
| `/courses` | List available levels |
| `/start_course A1` | Start a course |
| `/continue` | Resume current lesson |
| `/restart` | Restart current lesson |
| `/vocab <word>` | Learn a word + add to SRS |
| `/review` | Review due SRS cards |
| `/grade <word> <0-5>` | Grade your recall |
| `/grammar` | Grammar practice |
| `/check <sentence>` | Analyze sentence errors |
| `/talk <message>` | Free conversation mode |
| `/plan` | Personalized weekly plan |
| `/today` | Daily mission |
| `/progress` | View learning stats |

## 📁 Project Structure

```
├── bot.py               # Telegram bot entry point
├── config.py            # Environment config
├── agents.py            # LLM agent wrappers
├── graph.py             # LangGraph pipeline
├── course_loader.py     # Google Sheets course loader
├── course_rag.py        # RAG over course content
├── build_course_rag.py  # Build ChromaDB index
├── sheets_loader.py     # Google Sheets API client
├── storage.py           # SQLite storage layer
├── progress.py          # Progress & mastery tracking
├── repetition.py        # Spaced repetition (SM-2)
├── rag_memory.py        # Vocabulary vector memory
├── voice.py             # Speech-to-text (Whisper)
├── tts.py               # Text-to-speech (Edge TTS)
├── pronunciation.py     # Pronunciation scoring
├── schemas.py           # Pydantic schemas
├── curriculum_agent.py  # Weekly plan generator
├── assessment_agent.py  # Answer assessment agent
├── error_agent.py       # Error analysis agent
├── misconception_agent.py # Misconception detection
└── test_setup.py        # Setup verification script
```

## 📄 License

MIT

