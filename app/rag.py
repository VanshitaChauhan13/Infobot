from pathlib import Path
from typing import List, Dict, Any, Optional
import json
import re
import zipfile
import xml.etree.ElementTree as ET
import csv
import io
import hashlib

CHROMA_DIR = Path("data/chroma")
SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".html",
    ".htm",
    ".docx",
    ".rtf",
}


class RAGService:
    def __init__(
        self,
        ollama_base_url: str,
        llm_model: str,
        embedding_model: str,
        fallback_llm_model: Optional[str] = None,
    ):
        self.ollama_base_url = ollama_base_url
        self.llm_model = llm_model
        self.embedding_model = embedding_model
        self.fallback_llm_model = fallback_llm_model
        self.embeddings: Optional[Any] = None
        self.llm: Optional[Any] = None
        self.fallback_llm: Optional[Any] = None
        self.answer_cache: Dict[str, str] = {}

    def _ensure_clients(self) -> None:
        # Lazy initialization avoids blocking app startup when Ollama is not ready.
        try:
            from langchain_ollama import ChatOllama, OllamaEmbeddings
        except ImportError as exc:
            raise RuntimeError(
                "Failed to import Ollama client libraries. Please verify your Python environment and installed packages."
                f" ({type(exc).__name__}: {exc})"
            ) from exc

        if self.embeddings is None:
            self.embeddings = OllamaEmbeddings(
                base_url=self.ollama_base_url,
                model=self.embedding_model,
            )

        if self.llm is None:
            self.llm = ChatOllama(
                base_url=self.ollama_base_url,
                model=self.llm_model,
                temperature=0.2,
                num_predict=400,
            )

        if self.fallback_llm is None and self.fallback_llm_model:
            self.fallback_llm = ChatOllama(
                base_url=self.ollama_base_url,
                model=self.fallback_llm_model,
                temperature=0.2,
                num_predict=400,
            )

    def summarize_title(self, question: str) -> str:
        self._ensure_clients()
        if self.llm is None:
            raise RuntimeError("Primary LLM is not initialized")

        from langchain_core.prompts import ChatPromptTemplate

        prompt = ChatPromptTemplate.from_template("""
You are a strict document-based AI assistant.

Answer ONLY from the provided context.
Do NOT use outside knowledge.
Do NOT add information not present in context.

If something is not in context, ignore it.

### Instructions:
- Use exact concepts from context
- Do NOT hallucinate
- Do NOT change terminology
- Stay faithful to document
- Do not generalize beyond the context
- Mention specific task or experiment if given

### Format:
Answer:
<detailed explanation strictly from context>

Key Points:
- point 1
- point 2
- point 3

Context:
{context}

Question:
{question}
""")
        messages = prompt.format_messages(question=question.strip())
        try:
            result = self.llm.invoke(messages)
        except Exception as err:
            if self.fallback_llm is None:
                raise
            result = self.fallback_llm.invoke(messages)

        title = result.content if hasattr(result, "content") else str(result)
        title = title.splitlines()[0].strip().strip('"“”\'')
        title = re.sub(r"\s+", " ", title).strip()
        words = title.split()
        if len(words) > 8:
            title = " ".join(words[:8])
        if not title:
            title = "Research Question Chat"
        return title

    def _get_store(self, chat_id: str):
        try:
            from langchain_chroma import Chroma
        except Exception as exc:
            raise RuntimeError(
                "Failed to initialize Chroma vector store."
                " This can happen when sqlite3 is too old or the chromadb dependency is incompatible."
                f" ({type(exc).__name__}: {exc})"
            ) from exc

        self._ensure_clients()
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        return Chroma(
            collection_name=f"paper_{chat_id}",
            persist_directory=str(CHROMA_DIR),
            embedding_function=self.embeddings,
        )

    def _extract_docx_text(self, file_path: str) -> str:
        # DOCX is a zip; main textual content is inside word/document.xml.
        with zipfile.ZipFile(file_path, "r") as zf:
            with zf.open("word/document.xml") as xml_file:
                xml_bytes = xml_file.read()

        root = ET.fromstring(xml_bytes)
        texts = []
        for node in root.iter():
            if node.tag.endswith("}t") and node.text:
                texts.append(node.text)
        return "\n".join(texts)

    def _extract_html_text(self, raw: str) -> str:
        no_script = re.sub(r"<script[\s\S]*?</script>", " ", raw, flags=re.IGNORECASE)
        no_style = re.sub(r"<style[\s\S]*?</style>", " ", no_script, flags=re.IGNORECASE)
        no_tags = re.sub(r"<[^>]+>", " ", no_style)
        return re.sub(r"\s+", " ", no_tags).strip()

    def _read_text_with_fallback(self, path: Path) -> str:
        raw_bytes = path.read_bytes()
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                return raw_bytes.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="ignore")

    def _extract_csv_text(self, path: Path) -> str:
        raw = self._read_text_with_fallback(path)
        reader = csv.reader(io.StringIO(raw))
        rows = []
        for row in reader:
            cleaned = [cell.strip() for cell in row if cell.strip()]
            if cleaned:
                rows.append(" | ".join(cleaned))
        return "\n".join(rows)

    def _load_documents(self, file_path: str, original_filename: str) -> List[Any]:
        suffix = Path(original_filename).suffix.lower()

        if suffix not in SUPPORTED_EXTENSIONS:
            supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise ValueError(f"Unsupported file type: {suffix}. Supported: {supported}")

        if suffix == ".pdf":
            try:
                from langchain_community.document_loaders import PyPDFLoader

                loader = PyPDFLoader(file_path)
                return loader.load()
            except Exception:
                from pypdf import PdfReader

                reader = PdfReader(file_path)
                pages = [page.extract_text() or "" for page in reader.pages]
                content = "\n\n".join(pages).strip()
                if not content:
                    raise ValueError("PDF file contains no extractable text")

                from langchain_core.documents import Document

                return [Document(page_content=content, metadata={"source": original_filename})]

        path = Path(file_path)
        if suffix == ".docx":
            content = self._extract_docx_text(file_path)
        elif suffix == ".csv":
            content = self._extract_csv_text(path)
        elif suffix in {".html", ".htm"}:
            raw = self._read_text_with_fallback(path)
            content = self._extract_html_text(raw)
        elif suffix == ".json":
            raw = self._read_text_with_fallback(path)
            parsed = json.loads(raw)
            content = json.dumps(parsed, ensure_ascii=False, indent=2)
        else:
            content = self._read_text_with_fallback(path)

        if not content.strip():
            raise ValueError("File is empty or has no extractable text")

        from langchain_core.documents import Document

        return [Document(page_content=content, metadata={"source": original_filename})]

    def index_document(self, chat_id: str, file_path: str, original_filename: str) -> int:
        docs = self._load_documents(file_path=file_path, original_filename=original_filename)
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1200,
            chunk_overlap=100,
        )
        chunks = splitter.split_documents(docs)

        for chunk in chunks:
            chunk.metadata["chat_id"] = chat_id
            chunk.metadata["source_type"] = "research_document"
            chunk.metadata["filename"] = original_filename

        store = self._get_store(chat_id)
        store.add_documents(chunks)
        return len(chunks)

    def delete_document(self, chat_id: str, filename: str) -> None:
        store = self._get_store(chat_id)
        try:
            store.delete(where={"chat_id": chat_id, "filename": filename})
        except TypeError:
            store.delete(ids=None, where={"chat_id": chat_id, "filename": filename})
        except Exception as exc:
            raise RuntimeError(
                f"Failed to remove indexed document '{filename}' for chat {chat_id}"
            ) from exc

    def ask(self, chat_id: str, question: str, history: List[Dict[str, Any]]) -> str:
        cache_key = hashlib.sha256(
            f"{chat_id}::{question.strip().lower()}".encode("utf-8")
        ).hexdigest()
        cached = self.answer_cache.get(cache_key)
        if cached:
            return cached

        store = self._get_store(chat_id)
        retriever = store.as_retriever(
            search_type="mmr",
            search_kwargs={"k": 4, "fetch_k": 12}
            )

        docs = retriever.invoke(question)
        print("\n===== RETRIEVED DOCS =====")
        for i, d in enumerate(docs):
            print(f"\nChunk {i+1}:\n", d.page_content[:300])

        context_parts = []
        for i, d in enumerate(docs):
            chunk = d.page_content.strip().replace("\n", " ")
            context_parts.append(f"[Source {i+1}]: {chunk[:800]}")

        context = "\n\n".join(context_parts)
        print("\n===== FINAL CONTEXT =====\n", context[:1000])

        recent_history = history[-6:] if history else []
        history_text = "\n".join(
            [f"{m['role'].upper()}: {m['content']}" for m in recent_history]
        )

        from langchain_core.prompts import ChatPromptTemplate

        prompt = ChatPromptTemplate.from_template("""
You are a strict document-based AI assistant.

Answer ONLY from the provided context. Do NOT guess.

If not found in context, say: "I could not find this in the uploaded document."

Instructions:
- Be precise and factual
- If multiple answers exist in context, list all of them
- Prefer exact details
- Use bullet points with "-"
- Do NOT use markdown or bold

Context:
{context}

Question:
{question}
""")

        chain_input = {
            "history": history_text,
            "context": context,
            "question": question,
        }

        messages = prompt.format_messages(**chain_input)
        self._ensure_clients()
        if self.llm is None:
            raise RuntimeError("Primary LLM is not initialized")

        try:
            result = self.llm.invoke(messages)
            answer = result.content if hasattr(result, "content") else str(result)
            self.answer_cache[cache_key] = answer
            return answer
        except Exception as first_error:
            # Some local Ollama setups cannot keep llama3 alive on limited RAM/VRAM.
            # If a fallback model exists, retry once with it instead of failing the API.
            if self.fallback_llm is None:
                raise

            try:
                result = self.fallback_llm.invoke(messages)
                answer = result.content if hasattr(result, "content") else str(result)
                self.answer_cache[cache_key] = answer
                return answer
            except Exception:
                raise first_error
