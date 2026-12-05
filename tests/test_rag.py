"""Store-document retrieval with a fake embedder (no Ollama needed)."""

import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from core import models as m
from core.chat.llm import LLMUnavailable
from core.chat.rag import (
    DOCUMENT_PREFIX,
    QUERY_PREFIX,
    RAG,
    RAGIndexError,
    chunk_text,
    parse_document,
)
from core.store import Store, StoreError

REAL_DOCS = Path(__file__).resolve().parent.parent / "data" / "rag"
VOCAB = ["hours", "open", "vip", "discount", "manager", "reports", "team", "fine"]


class FakeLLM:
    """Embeds text as counts of a few keywords, so similarity is predictable."""

    embed_model = "fake-embed"

    def __init__(self, fail=False):
        self.fail = fail
        self.seen = []

    def embed(self, texts):
        items = [texts] if isinstance(texts, str) else list(texts)
        self.seen.extend(items)
        if self.fail:
            raise LLMUnavailable("down")
        rows = []
        for text in items:
            words = re.findall(r"[a-z]+", text.lower())
            rows.append([float(words.count(v)) for v in VOCAB] + [0.01])
        return np.array(rows, dtype=np.float32)


def write_doc(folder, name, title, min_role, body):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.txt").write_text(
        f"title: {title}\nmin_role: {min_role}\n---\n{body}\n", encoding="utf-8"
    )


@pytest.fixture
def store(tmp_path):
    folder = tmp_path / "rag"
    write_doc(folder, "hours", "Store hours", "VS", "We are open. Hours: open 9 to 8.")
    write_doc(folder, "vip", "VIP perks", "VC", "VIP discount: vip customers get 10%.")
    write_doc(folder, "manual", "Handbook", "SU", "The manager checks reports weekly.")
    return Store(tmp_path)


def docs_for(store, role):
    return [
        d
        for d in store.load("documents")
        if m.ROLE_RANK[d.min_role] <= m.ROLE_RANK[role]
    ]


# --- Parsing and chunking -------------------------------------------------------


def test_parse_document_reads_header_and_body():
    title, role, body = parse_document("title: VIP perks\nmin_role: vc\n---\nText.\n")
    assert (title, role, body) == ("VIP perks", "VC", "Text.")


def test_min_role_defaults_to_visitor():
    assert parse_document("title: FAQ\n---\nBody")[1] == m.VS


@pytest.mark.parametrize(
    "text",
    ["no header at all", "min_role: VS\n---\nbody", "title: X\nmin_role: BOSS\n---\nb"],
)
def test_bad_headers_are_rejected(text):
    with pytest.raises(ValueError):
        parse_document(text)


def test_short_paragraphs_are_packed_together():
    assert chunk_text("one two\n\nthree four\n\nfive", max_words=4) == [
        "one two three four",
        "five",
    ]


def test_long_paragraph_is_split_on_word_boundaries():
    text = " ".join(f"w{i}" for i in range(10))
    assert [len(c.split()) for c in chunk_text(text, max_words=4)] == [4, 4, 2]


def test_empty_text_has_no_chunks():
    assert chunk_text("") == []


def test_every_real_store_document_parses():
    files = sorted(REAL_DOCS.glob("*.txt"))
    assert files, "data/rag/ should hold the store documents"
    roles = {parse_document(f.read_text("utf-8"))[1] for f in files}
    assert {m.VS, m.RC, m.VC, m.SU} <= roles  # every role has something extra


# --- Rebuild ------------------------------------------------------------------


def test_rebuild_registers_documents_chunks_and_vectors(store):
    llm = FakeLLM()
    count = RAG(store, llm).rebuild()

    assert count == 3
    docs = {d.doc_id: d for d in store.load("documents")}
    assert docs["vip"].min_role == m.VC
    assert docs["hours"].file_path == "rag/hours.txt"
    assert {c.model_id for c in store.load("chunks")} == {"fake-embed"}
    vectors, ids = store.load_vectors("rag")
    assert vectors.shape[0] == len(ids) == 3
    assert all(text.startswith(DOCUMENT_PREFIX) for text in llm.seen)


def test_rebuild_with_ollama_down_writes_nothing(store):
    with pytest.raises(LLMUnavailable):
        RAG(store, FakeLLM(fail=True)).rebuild()
    assert store.load("documents") == []
    assert store.load_vectors("rag") is None


def test_rebuild_reports_a_broken_document(store):
    (store.path("rag") / "broken.txt").write_text("no header", encoding="utf-8")
    with pytest.raises(StoreError, match="broken.txt"):
        RAG(store, FakeLLM()).rebuild()


def test_rebuild_indexes_the_real_documents(tmp_path):
    shutil.copytree(REAL_DOCS, tmp_path / "rag")
    store = Store(tmp_path)
    assert RAG(store, FakeLLM()).rebuild() >= 8


# --- Retrieval and role gating ---------------------------------------------------


def test_best_matching_chunk_comes_first(store):
    rag = RAG(store, FakeLLM())
    rag.rebuild()

    hits = rag.retrieve("What are your hours?", docs_for(store, m.VS))

    assert hits[0].doc_id == "hours"
    assert hits[0].title == "Store hours"
    assert hits[0].score > 0.4


def test_question_is_embedded_as_a_query(store):
    llm = FakeLLM()
    rag = RAG(store, llm)
    rag.rebuild()
    rag.retrieve("hours?", docs_for(store, m.VS))

    assert llm.seen[-1] == QUERY_PREFIX + "hours?"


def test_visitor_never_receives_vip_or_manager_chunks(store):
    rag = RAG(store, FakeLLM())
    rag.rebuild()

    hits = rag.retrieve("vip discount manager reports", docs_for(store, m.VS), k=10)

    assert {h.doc_id for h in hits} == {"hours"}


def test_each_role_sees_its_own_level_and_below(store):
    rag = RAG(store, FakeLLM())
    rag.rebuild()
    question = "vip discount manager reports hours"

    def seen(role):
        return {h.doc_id for h in rag.retrieve(question, docs_for(store, role), k=10)}

    assert seen(m.RC) == {"hours"}
    assert seen(m.VC) == {"hours", "vip"}
    assert seen(m.SU) == {"hours", "vip", "manual"}


def test_k_limits_results(store):
    rag = RAG(store, FakeLLM())
    rag.rebuild()
    assert len(rag.retrieve("hours", docs_for(store, m.SU), k=2)) == 2
    assert rag.retrieve("hours", docs_for(store, m.SU), k=0) == []


def test_no_index_yet_means_no_results(store):
    store.save_document(m.StoreDocument("hours", "Store hours", "rag/hours.txt"))
    assert RAG(store, FakeLLM()).retrieve("hours", docs_for(store, m.VS)) == []


def test_index_from_another_embedding_model_must_be_rebuilt(store):
    rag = RAG(store, FakeLLM())
    rag.rebuild()
    store.save_vectors("rag", np.ones((3, 2), dtype=np.float32), ["a", "b", "c"])

    with pytest.raises(RAGIndexError):
        rag.retrieve("hours", docs_for(store, m.VS))
