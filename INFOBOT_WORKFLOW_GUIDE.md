# InfoBot Overall Workflow Guide

## 1. Bot Identity

**Bot Name:** InfoBot  
**Project Type:** Document-aware AI assistant using Retrieval-Augmented Generation (RAG)  
**Primary Goal:** Let users upload files, ask questions, and receive answers grounded in uploaded content.

InfoBot is designed so each chat acts like a separate workspace. Documents uploaded in one chat are indexed only for that chat, and questions are answered using that chat’s document knowledge plus recent message history.

---

## 2. What InfoBot Does End-to-End

At a high level, InfoBot follows this cycle:

1. User creates or opens a chat.
2. User uploads one or more documents.
3. Backend extracts text and splits it into chunks.
4. Chunks are embedded and saved in Chroma vector store.
5. User asks a question.
6. Relevant chunks are retrieved from Chroma.
7. LLM receives: question + retrieved context + recent chat history.
8. LLM generates an answer.
9. User question and assistant answer are saved in SQLite.
10. UI refreshes and shows complete conversation.

---

## 3. Core Components and Responsibilities

## 3.1 Frontend (UI)

- Single-page interface in `static/index.html`.
- Shows chat list in sidebar.
- Allows creating/deleting chats.
- Supports multi-file upload.
- Sends questions and displays responses.
- Renders uploaded file chips and chat history.

## 3.2 FastAPI Backend

- Main server in `app/main.py`.
- Exposes API endpoints for chat, upload, and ask operations.
- Validates request flow and error conditions.
- Coordinates DB operations and RAG service.

## 3.3 Database Layer (SQLite)

- Implemented in `app/db.py`.
- Stores:
  - chats
  - papers
  - messages
- Maintains persistent chat history and file metadata.

## 3.4 RAG Engine

- Implemented in `app/rag.py`.
- Handles:
  - file content extraction
  - chunking
  - embedding
  - vector retrieval
  - prompt construction
  - LLM invocation
  - fallback model retry
  - answer caching

## 3.5 Data Storage

- Uploaded files: `data/uploads`
- Vector database: `data/chroma`
- Chat metadata and conversation history: `data/chat_history.db`

---

## 4. Startup Workflow

When InfoBot starts:

1. FastAPI app initializes.
2. CORS middleware is enabled.
3. Static directory is mounted.
4. `RAGService` is constructed with environment model settings.
5. On startup event, SQLite tables are initialized if missing.

Tables created automatically:

- `chats`
- `papers`
- `messages`

This means first launch and repeated launches are both safe.

---

## 5. Detailed Runtime Flows

## 5.1 Chat Creation Flow

**Trigger:** User clicks `+ New Chat`

1. Frontend sends `POST /api/chats` with title.
2. Backend creates UUID for chat.
3. Backend stores chat in SQLite with UTC timestamp.
4. Frontend updates sidebar and opens the new chat.

## 5.2 Chat Loading Flow

**Trigger:** User opens an existing chat.

1. Frontend calls `GET /api/chats/{chat_id}`.
2. Backend returns:
   - chat metadata
   - uploaded paper list
   - full ordered message history
3. UI renders file chips and conversation bubbles.

## 5.3 Document Upload and Indexing Flow

**Trigger:** User uploads file(s).

1. Frontend sends multipart `POST /api/chats/{chat_id}/upload`.
2. Backend validates file extension.
3. Backend validates chat existence.
4. Backend sanitizes filename and saves into `data/uploads`.
5. Backend calls `RAGService.index_document(...)`.
6. RAG engine extracts text based on file type:
   - PDF via `PyPDFLoader`
   - DOCX via XML extraction from docx zip
   - CSV via row parsing
   - HTML via script/style/tag stripping
   - JSON via parse and pretty serialization
   - TXT/MD/RTF via text decoding fallback
7. Text is split into chunks using recursive splitter:
   - chunk size: 900
   - overlap: 100
8. Each chunk is tagged with metadata (`chat_id`, filename, source type).
9. Chunks are embedded and stored in Chroma collection for that chat.
10. Backend stores paper metadata into SQLite.
11. API returns indexed chunk count.

If parsing/indexing fails, saved file is removed and an error is returned.

## 5.4 Question-Answer Flow (Main Intelligence Path)

**Trigger:** User sends question.

1. Frontend sends `POST /api/chats/{chat_id}/ask`.
2. Backend validates:
   - non-empty question
   - valid chat
   - at least one uploaded document
3. Backend stores user message in SQLite.
4. Backend loads message history for context.
5. Backend calls `RAGService.ask(...)`.
6. RAG engine checks answer cache using hash(chat_id + normalized question).
7. If not cached:
   - retrieves top `k=3` chunks from chat-specific vector store
   - joins and trims context
   - takes recent history (last 6 messages)
   - builds prompt with rules for grounded and concise answering
8. LLM generates answer (primary model).
9. If primary model fails and fallback exists, fallback model is used once.
10. Answer is cached and returned.
11. Backend stores assistant message in SQLite.
12. Frontend reloads and displays updated messages.

---

## 6. API Contract Summary

- `GET /` -> Serve InfoBot web UI
- `POST /api/chats` -> Create chat session
- `GET /api/chats` -> List all chats
- `GET /api/chats/{id}` -> Get one chat with papers and messages
- `DELETE /api/chats/{id}` -> Remove chat and associated records
- `POST /api/chats/{id}/upload` -> Upload and index document
- `POST /api/chats/{id}/ask` -> Ask grounded question

---

## 7. Data Model Overview

## 7.1 chats

- `id` (TEXT, primary key)
- `title` (TEXT)
- `created_at` (TEXT, ISO UTC)

## 7.2 papers

- `id` (TEXT, primary key)
- `chat_id` (TEXT, foreign key to chats)
- `filename` (TEXT)
- `uploaded_at` (TEXT, ISO UTC)

## 7.3 messages

- `id` (TEXT, primary key)
- `chat_id` (TEXT, foreign key to chats)
- `role` (`user` or `assistant`)
- `content` (TEXT)
- `created_at` (TEXT, ISO UTC)

---

## 8. Isolation and Context Strategy

InfoBot keeps retrieval isolated by chat using a dedicated Chroma collection name per chat (`paper_<chat_id>`).  
This gives clean separation between different user sessions and avoids context leakage across chats.

Conversation context is maintained by sending only recent messages (last 6) to the LLM, which balances coherence and prompt size control.

---

## 9. Reliability and Error Handling

InfoBot explicitly handles common runtime issues:

- Unsupported file types -> HTTP 400
- Missing chat -> HTTP 404
- Empty question -> HTTP 400
- Asking before upload -> HTTP 400
- Parsing/index failures -> upload cleanup + error message
- Primary model failure -> automatic fallback model retry

This keeps the user flow stable even on low-resource machines.

---

## 10. Typical User Journey

1. Open InfoBot in browser.
2. Create a chat (for a topic/project).
3. Upload documents.
4. Ask focused questions.
5. Read grounded responses.
6. Continue follow-up questions.
7. Reopen chat later with complete history preserved.

---

## 11. Mental Model (Quick)

Think of InfoBot as 3 connected layers:

1. **Memory Layer**: SQLite stores chats/messages + Chroma stores semantic chunks.
2. **Reasoning Layer**: RAG service retrieves relevant chunks and prompts LLM.
3. **Experience Layer**: Frontend gives ChatGPT-style interaction.

When user asks a question, InfoBot does not answer from raw model memory first; it first fetches relevant document evidence from vector storage, then answers.

---

## 12. Supported File Types

Current supported extensions:

- `.pdf`
- `.txt`
- `.md`
- `.csv`
- `.json`
- `.html`
- `.htm`
- `.docx`
- `.rtf`

---

## 13. Environment and Model Settings

Configurable via environment variables:

- `OLLAMA_BASE_URL` (default: `http://localhost:11434`)
- `OLLAMA_LLM_MODEL` (primary generation model)
- `OLLAMA_FALLBACK_LLM_MODEL` (fallback generation model)
- `OLLAMA_EMBEDDING_MODEL` (embedding model for retrieval)

---

## 14. Why This Workflow Works

InfoBot’s workflow is effective because it combines:

- persistent conversation memory
- document-grounded retrieval
- local/offline model inference
- session isolation per chat
- practical failure handling

This makes InfoBot suitable for thesis projects, research assistance, and document-centric Q&A systems where traceable and relevant responses matter.

---

## 15. One-Line Summary

**InfoBot is a chat-first, document-grounded assistant where each chat owns its own indexed knowledge base, and every answer is produced by combining retrieved document context with recent conversation history.**
