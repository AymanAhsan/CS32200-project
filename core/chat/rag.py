"""Retrieval over the store documents in data/rag/ (UC-05).

Each document is a text file with a small header:

    title: Store hours
    min_role: VS
    ---
    The store is open ...

``RAG.rebuild()`` registers every document, splits it into chunks, embeds the
chunks with Ollama and saves the vectors as the "rag" index. ``RAG.retrieve()``
embeds a question and returns the closest chunks, but only from documents the
asker's role may see, so access control happens in code before any prompt.

Rebuild from the command line with ``python -m core.chat.rag``.
"""

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from core import config
from core import models as m
from core.chat.llm import LLM
from core.store import Store, StoreError
from core.vector_index import VectorIndex

log = logging.getLogger(__name__)

INDEX_NAME = "rag"
DOCS_DIR = "rag"  # relative to the data directory
# nomic-embed-text works best when queries and documents are marked this way
QUERY_PREFIX = "search_query: "
DOCUMENT_PREFIX = "search_document: "


class RAGIndexError(Exception):
    """The saved index cannot be used; rebuild it."""


@dataclass
class Retrieved:
    doc_id: str
    chunk_no: int
    title: str
    text: str
    score: float


def parse_document(text: str) -> tuple[str, str, str]:
    """Split a store document into (title, min_role, body)."""
    header, separator, body = text.partition("\n---")
    if not separator:
        raise ValueError("The document needs a header ending with a '---' line")
    fields = {}
    for line in header.strip().splitlines():
        key, colon, value = line.partition(":")
        if colon:
            fields[key.strip().lower()] = value.strip()
    title = fields.get("title", "")
    min_role = fields.get("min_role", m.VS).upper()
    if not title:
        raise ValueError("The document header needs a title")
    if min_role not in m.ROLE_RANK:
        raise ValueError(f"Unknown min_role: {min_role}")
    return title, min_role, body.strip()


def chunk_text(text: str, max_words: int = config.RAG_CHUNK_WORDS) -> list[str]:
    """Pack whole paragraphs into chunks of about max_words words.

    A paragraph longer than max_words is split on word boundaries.
    """
    if max_words <= 0:
        raise ValueError("max_words must be positive")
    pieces: list[list[str]] = []
    for paragraph in re.split(r"\n\s*\n", text):
        words = paragraph.split()
        for start in range(0, len(words), max_words):
            pieces.append(words[start : start + max_words])
    chunks: list[str] = []
    current: list[str] = []
    for words in pieces:
        if current and len(current) + len(words) > max_words:
            chunks.append(" ".join(current))
            current = []
        current = current + words
    if current:
        chunks.append(" ".join(current))
    return chunks


def chunk_id(doc_id: str, chunk_no: int) -> str:
    return f"{doc_id}#{chunk_no}"


class RAG:
    def __init__(self, store: Store, llm: LLM | None = None) -> None:
        self.store = store
        self.llm = llm or LLM()

    def rebuild(self) -> int:
        """Re-index every document in data/rag/. Returns the number of chunks.

        Raises LLMUnavailable if Ollama cannot embed, and StoreError if a
        document cannot be read; the previous index is then left as it was.
        """
        folder = self.store.path(DOCS_DIR)
        files = sorted(folder.glob("*.txt")) if folder.is_dir() else []
        prepared = []
        for path in files:
            try:
                title, min_role, body = parse_document(path.read_text("utf-8"))
            except (OSError, ValueError) as error:
                raise StoreError(f"{path.name}: {error}") from error
            doc = m.StoreDocument(
                doc_id=path.stem,
                title=title,
                file_path=f"{DOCS_DIR}/{path.name}",
                min_role=min_role,
            )
            chunks = [
                m.DocChunk(path.stem, n, text, model_id=self.llm.embed_model)
                for n, text in enumerate(chunk_text(body))
            ]
            prepared.append((doc, chunks))

        texts = [DOCUMENT_PREFIX + c.text for _, chunks in prepared for c in chunks]
        vectors = self.llm.embed(texts)  # before any write, so failure changes nothing
        ids = [chunk_id(c.doc_id, c.chunk_no) for _, cs in prepared for c in cs]
        for doc, chunks in prepared:
            self.store.save_document(doc)
            self.store.save_chunks(doc.doc_id, chunks)
        if ids:
            self.store.save_vectors(INDEX_NAME, vectors, ids)
        return len(ids)

    def retrieve(
        self,
        question: str,
        documents: list[m.StoreDocument],
        k: int = config.RAG_TOP_K,
    ) -> list[Retrieved]:
        """The k best chunks from the given (already role-filtered) documents.

        Returns [] when the index has not been built yet. Raises LLMUnavailable
        if the question cannot be embedded, and RAGIndexError if the saved index
        is unreadable or was built with a different embedding model.
        """
        allowed = {d.doc_id: d for d in documents}
        if not allowed or k <= 0:
            return []
        try:
            index = VectorIndex.load(self.store, INDEX_NAME)
            chunks = {
                chunk_id(c.doc_id, c.chunk_no): c for c in self.store.load("chunks")
            }
        except StoreError as error:
            raise RAGIndexError(str(error)) from error
        if index is None or len(index) == 0:
            return []
        query = self.llm.embed(QUERY_PREFIX + question)[0]
        try:
            ranked = index.search(query, len(index))
        except ValueError as error:
            raise RAGIndexError(
                "The store documents index is out of date; rebuild it"
            ) from error
        results = []
        for cid, score in ranked:
            chunk = chunks.get(cid)
            if chunk is None or chunk.doc_id not in allowed:
                continue  # another role's document, or a stale row
            title = allowed[chunk.doc_id].title
            results.append(
                Retrieved(chunk.doc_id, chunk.chunk_no, title, chunk.text, score)
            )
            if len(results) == k:
                break
        return results


def main() -> int:
    store = Store()
    try:
        count = RAG(store).rebuild()
    except Exception as error:  # noqa: BLE001 - report any failure in one line
        print(f"Could not rebuild the store documents index: {error}")
        return 1
    print(f"Indexed {count} chunks from {Path(store.path(DOCS_DIR))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
