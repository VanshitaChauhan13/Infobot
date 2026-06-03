# Research Paper AI Chatbot

A ChatGPT-style chatbot that processes research papers using RAG, LangChain, Ollama LLM, and vector storage.

## Features

✅ **PDF Upload & Indexing**: Upload research papers; automatically chunked and indexed using Chroma vector DB
✅ **RAG Pipeline**: Retrieves relevant paper sections then generates answers with Ollama LLM
✅ **Chat History**: Every chat and message persisted in SQLite; carry context across questions
✅ **ChatGPT UI**: Modern dark-themed interface with sidebar chat list, upload UI, and message history
✅ **Offline-First**: Uses Ollama for local LLM inference (no API keys needed)
✅ **Context Memory**: Recent chat history passed to LLM for coherent multi-turn conversations

## Tech Stack

- **Backend**: FastAPI + SQLite + LangChain
- **LLM**: Ollama (llama3 model)
- **Embeddings**: Ollama nomic-embed-text
- **Vector DB**: Chroma
- **Frontend**: Vanilla HTML/CSS/JS (ChatGPT-style UI)
- **PDF Processing**: PyPDF
- **RAG**: LangChain with recursive text splitting

## Quick Start

### 1. Install Ollama
Download and install **Ollama** from [ollama.ai](https://ollama.ai)

### 2. Pull Models
```bash
ollama pull llama3
ollama pull nomic-embed-text
```

### 3. Start Ollama Server
```bash
ollama serve
# Runs on http://localhost:11434
```

### 4. Install Python Dependencies
- Recommended Python: `3.11` or newer
- Required SQLite: `3.35.0` or newer

```bash
cd InfoBot
pip install -r requirements.txt
```

### 5. Run FastAPI Server
```bash
cd InfoBot
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 6. Open UI
Open browser: **http://localhost:8000**

## Usage

1. Click **New Chat** to create a research session
2. Click **📎 Upload PDF** to attach a research paper
3. Type questions in the text box (Ctrl+Enter or click Send)
4. Chat history is saved per research paper session
5. Switch between chats in the left sidebar

## File Structure

```
InfoBot/
├── app/
│   ├── main.py          # FastAPI routes & server
│   ├── rag.py           # LangChain RAG pipeline
│   ├── db.py            # SQLite chat & message storage
│   └── models.py        # Pydantic request schemas
├── static/
│   └── index.html       # ChatGPT-style UI
├── data/
│   ├── uploads/         # Uploaded PDF files
│   ├── chroma/          # Vector database
│   └── chat_history.db  # SQLite database
└── requirements.txt     # Python dependencies
```

## Environment Variables

```bash
# Optional (defaults shown)
export OLLAMA_BASE_URL=http://localhost:11434
export OLLAMA_LLM_MODEL=llama3
export OLLAMA_EMBEDDING_MODEL=nomic-embed-text
```

## API Endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/` | Serve UI |
| POST | `/api/chats` | Create new chat |
| GET | `/api/chats` | List all chats |
| GET | `/api/chats/{id}` | Get chat + papers + messages |
| POST | `/api/chats/{id}/upload` | Upload PDF & index |
| POST | `/api/chats/{id}/ask` | Ask question with RAG |

## Performance Tips

- Chunk size: 1200 tokens (configurable in `rag.py`)
- K (retrieval): 5 documents per query
- Temperature: 0.2 (accurate, deterministic answers)
- Model: llama3 (7B params; adjust for GPU if available)

## Troubleshooting

**Q: "Failed to connect to Ollama"**
- Ensure Ollama server is running: `ollama serve`
- Check `OLLAMA_BASE_URL` is correct

**Q: Slow responses**
- Run Ollama on GPU or increase system RAM
- Download larger model: `ollama pull llama2-uncensored` (requires more VRAM)

**Q: PDF not indexed**
- Confirm PDF is valid (not image-only or corrupted)
- Check `data/uploads/` folder for file

## License

MIT
