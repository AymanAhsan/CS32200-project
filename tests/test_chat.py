"""Store assistant routing (UC-05): role gating, RAG-or-LLM and answer labels."""

from dataclasses import replace
from pathlib import Path

import pytest

from core import config
from core import models as m
from core.chat.llm import UNAVAILABLE, LLMUnavailable
from core.chat.rag import RAG, RAGIndexError, Retrieved
from core.chat.router import (
    CATALOGUE_LABEL,
    INDEX_MISSING,
    LLM_LABEL,
    RAG_LABEL,
    ChatRouter,
    build_prompt,
)
from core.store import Store

CHAT_PAGE = Path(__file__).resolve().parent.parent / "pages" / "4_Chat.py"
HOURS = Retrieved("hours", 0, "Store hours", "Open 9 AM to 8 PM.", 0.9)


class FakeLLM:
    chat_model = "fake-chat"
    embed_model = "fake-embed"

    def __init__(self, answer="Sure!", fail=False):
        self.answer = answer
        self.fail = fail
        self.prompts = []

    def generate(self, prompt, system=None):
        self.prompts.append((prompt, system))
        if self.fail:
            raise LLMUnavailable("down")
        return self.answer

    def embed(self, texts):  # used only by the real-RAG test
        raise LLMUnavailable("down")


class FakeRAG:
    def __init__(self, hits=(), error=None):
        self.hits = list(hits)
        self.error = error
        self.calls = []

    def retrieve(self, question, documents, k=config.RAG_TOP_K):
        self.calls.append((question, {d.doc_id for d in documents}))
        if self.error:
            raise self.error
        return self.hits[:k]


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path)
    store.create_user("su1", "Manager", role=m.SU)
    store.create_user("rc1", "Rita", balance=42.5)
    store.create_user("rc2", "Other customer", balance=999)
    store.create_user("vc1", "Victor", role=m.VC, balance=10)
    store.save_book(
        {
            "book_id": "gb1342",
            "title": "Pride and Prejudice",
            "author": "Jane Austen",
            "category": "literature",
            "pub_date": "1813-01-28",
            "price": 12,
        }
    )
    for doc_id, role in [("hours", m.VS), ("vip_perks", m.VC), ("handbook", m.SU)]:
        store.save_document(m.StoreDocument(doc_id, doc_id, f"rag/{doc_id}.txt", role))
    store.save_lists(m.BookLists(no_order=["gb1342"]))
    sale = m.Order("rc2", ["gb1342"], 12, 0, 0, 12)
    store.commit(sale, store.get_user("rc2"), m.FinanceSummary(1234.5, 7, 3.0))
    return store


def ask(store, user_id, question="What are your hours?", hits=(), llm=None):
    llm = llm or FakeLLM()
    rag = FakeRAG(hits)
    user = store.get_user(user_id) if user_id else None
    answer = ChatRouter(store, llm, rag).ask(user, question)
    return answer, llm, rag


def system_prompt(llm):
    return llm.prompts[-1][1]


# --- Empty questions and outages ------------------------------------------------


@pytest.mark.parametrize("question", ["", "   ", None])
def test_empty_question_is_ignored(store, question):
    answer, llm, rag = ask(store, "rc1", question)
    assert answer is None
    assert llm.prompts == [] and rag.calls == []
    assert store.load("chats") == []


def test_ollama_down_says_unavailable_and_saves_nothing(store):
    answer, _, _ = ask(store, "rc1", llm=FakeLLM(fail=True))

    assert answer.text == UNAVAILABLE
    assert answer.label == "" and answer.answered_via is None
    assert store.load("chats") == []


def test_embedding_failure_also_says_unavailable(store):
    rag = FakeRAG(error=LLMUnavailable("down"))
    answer = ChatRouter(store, FakeLLM(), rag).ask(None, "hours?")
    assert answer.text == UNAVAILABLE


def test_missing_index_falls_back_to_llm_with_a_notice(store):
    rag = FakeRAG(error=RAGIndexError("unreadable"))
    answer = ChatRouter(store, FakeLLM(), rag).ask(None, "hours?")

    assert answer.label == LLM_LABEL
    assert answer.notice == INDEX_MISSING


# --- RAG or LLM, and labels ----------------------------------------------------


def test_good_match_is_answered_via_rag_with_the_documents(store):
    answer, llm, _ = ask(store, None, hits=[HOURS])

    assert answer.answered_via == "RAG"
    assert answer.label == RAG_LABEL == "(answered via RAG from local store documents)"
    assert answer.sources == ["Store hours"]
    assert "Open 9 AM to 8 PM." in system_prompt(llm)


def test_weak_match_goes_to_the_llm_without_the_documents(store):
    weak = replace(HOURS, score=config.RAG_THRESHOLD - 0.01)
    answer, llm, _ = ask(store, None, "Who wrote Hamlet?", hits=[weak])

    assert answer.answered_via == "LLM"
    assert (
        answer.label == LLM_LABEL == ("(answered by the LLM, not from local documents)")
    )
    assert answer.sources == []
    assert "Open 9 AM to 8 PM." not in system_prompt(llm)


def test_score_exactly_at_threshold_uses_rag(store):
    exact = replace(HOURS, score=config.RAG_THRESHOLD)
    answer, _, _ = ask(store, None, hits=[exact])
    assert answer.answered_via == "RAG"


def test_no_documents_at_all_goes_to_the_llm(store):
    answer, _, _ = ask(store, None, hits=[])
    assert answer.answered_via == "LLM"
    assert answer.top_score == 0.0


# --- Role gating ------------------------------------------------------------------


def test_documents_offered_to_retrieval_grow_with_role(store):
    def offered(user_id):
        return ask(store, user_id)[2].calls[0][1]

    assert offered(None) == {"hours"}
    assert offered("rc1") == {"hours"}
    assert offered("vc1") == {"hours", "vip_perks"}
    assert offered("su1") == {"hours", "vip_perks", "handbook"}


def test_visitor_prompt_has_books_but_no_accounts_or_finances(store):
    prompt = system_prompt(ask(store, None)[1])

    assert "Pride and Prejudice by Jane Austen" in prompt
    assert "visitor" in prompt
    for secret in ("ACCOUNT", "ORDERS", "FINANCE", "1,234.50", "Rita", "999"):
        assert secret not in prompt


def test_customer_sees_only_their_own_account(store):
    prompt = system_prompt(ask(store, "rc1", "What is my balance?")[1])

    assert "THE ASKER'S ACCOUNT" in prompt
    assert "$42.50" in prompt
    assert "Other customer" not in prompt and "$999.00" not in prompt
    assert "none" in prompt.split("THE ASKER'S ORDERS:")[1]  # not rc2's order
    assert "FINANCE" not in prompt and "1,234.50" not in prompt


def test_only_the_manager_gets_finances_lists_and_all_accounts(store):
    prompt = system_prompt(ask(store, "su1", "How much did we sell?")[1])

    assert "total sales $1,234.50, orders 7, fines collected $3.00" in prompt
    assert "no-order list: Pride and Prejudice" in prompt
    assert "rc2 (Other customer)" in prompt
    for user_id in ("rc1", "vc1"):
        assert "FINANCE" not in system_prompt(ask(store, user_id)[1])


def test_role_comes_from_the_stored_account_not_the_object_passed_in(store):
    spoofed = m.SuperUser("rc1", "Rita")  # claims to be a manager
    llm = FakeLLM()
    ChatRouter(store, llm, FakeRAG()).ask(spoofed, "sales?")

    assert "FINANCE" not in system_prompt(llm)
    assert store.load("chats")[0].role_at_time == m.RC


# --- Saved chats -----------------------------------------------------------------


def test_answer_is_saved_with_source_score_and_model(store):
    ask(store, "vc1", hits=[HOURS])

    (chat,) = store.load("chats")
    assert (chat.user_id, chat.role_at_time) == ("vc1", m.VC)
    assert chat.question == "What are your hours?"
    assert chat.answer == "Sure!"
    assert chat.answered_via == "RAG"
    assert chat.top_score == 0.9
    assert chat.retrieved == [{"doc_id": "hours", "chunk_no": 0, "similarity": 0.9}]
    assert chat.model_id == "fake-chat"


def test_visitor_chat_is_saved_without_an_account(store):
    ask(store, None)
    assert store.load("chats")[0].user_id is None


# --- With the real retriever ---------------------------------------------------


def test_real_rag_without_an_index_answers_from_the_llm(store):
    llm = FakeLLM()
    router = ChatRouter(store, llm, RAG(store, llm))
    answer = router.ask(None, "Who wrote Hamlet?")
    assert answer.answered_via == "LLM"


def test_prompt_lists_orders_with_titles(store):
    context = store.load_context(store.get_user("rc1"))
    context["orders"] = [m.Order("rc1", ["gb1342"], 12, 0, 1, 12)]
    prompt = build_prompt(context, [])
    assert "Pride and Prejudice; paid $12.00, fine $1.00" in prompt


# --- Chat page ---------------------------------------------------------------------


@pytest.fixture
def page(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    from core.chat.llm import LLM

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "page_data")
    monkeypatch.setattr(config, "DEV_MODE", False)
    Store()
    monkeypatch.setattr(RAG, "retrieve", lambda self, q, docs, k=3: [HOURS])
    replies = {"text": "We open at 9 AM.", "fail": False}

    def generate(self, prompt, system=None):
        if replies["fail"]:
            raise LLMUnavailable("down")
        return replies["text"]

    monkeypatch.setattr(LLM, "generate", generate)
    return AppTest.from_file(str(CHAT_PAGE), default_timeout=10), replies


def test_page_shows_answer_with_its_label(page):
    app, _ = page
    app.run()
    assert len(app.button) == 2  # suggested questions for a visitor
    app.chat_input[0].set_value("What are your hours?").run()

    assert not app.exception
    assert "We open at 9 AM." in [md.value for md in app.markdown]
    assert any(RAG_LABEL in c.value for c in app.caption)


def test_page_credits_the_catalogue_for_an_author_lookup(page):
    title = "A Christmas Carol in Prose; Being a Ghost Story of Christmas"
    store = Store()
    store.save_book(
        {
            "book_id": "carol",
            "title": title,
            "author": "Charles Dickens",
            "category": "literature",
            "price": 12,
        }
    )
    app, replies = page
    replies["fail"] = True
    app.run()
    app.chat_input[0].set_value(f"whose the author of **{title}**").run()

    assert not app.exception
    assert f"The author of {title} is Charles Dickens." in [
        message.value for message in app.markdown
    ]
    assert f"{CATALOGUE_LABEL} · {title}" in [caption.value for caption in app.caption]
    chat = store.load("chats")[-1]
    assert chat.answered_via == "CATALOGUE"
    assert chat.catalogue_book_id == "carol"


def test_page_shows_unavailable_message_when_ollama_is_down(page):
    app, replies = page
    replies["fail"] = True
    app.run()
    app.chat_input[0].set_value("Hi").run()

    assert not app.exception
    assert UNAVAILABLE in [md.value for md in app.markdown]


# --- Short prompts ---------------------------------------------------------------


def test_prompt_lists_only_books_related_to_the_question(store):
    for n in range(30):
        store.save_book(
            {
                "book_id": f"x{n}",
                "title": f"Filler Volume {n}",
                "author": "Somebody Else",
                "category": "misc",
                "pub_date": "1900-01-01",
                "price": 5,
            }
        )
    context = store.load_context(None)
    prompt = build_prompt(context, [], "Do you have anything by Jane Austen?")

    assert "Pride and Prejudice by Jane Austen" in prompt
    assert "Filler Volume" not in prompt
    assert "31 books in total" in prompt


def test_unrelated_question_gets_a_few_example_books_only(store):
    for n in range(30):
        store.save_book(
            {
                "book_id": f"x{n}",
                "title": f"Filler Volume {n}",
                "author": "Somebody Else",
                "category": "misc",
                "pub_date": "1900-01-01",
                "price": 5,
            }
        )
    prompt = build_prompt(store.load_context(None), [], "Who wrote Hamlet?")

    listed = [line for line in prompt.splitlines() if line.startswith("- ")]
    assert len(listed) == config.CHAT_MAX_BOOKS


def test_real_catalogue_prompt_stays_short():
    real = Store()  # the team's 100-book catalogue
    if len(real.load("books")) < 50:
        pytest.skip("needs the full catalogue")
    prompt = build_prompt(real.load_context(None), [], "What are your store hours?")
    assert len(prompt) < 2500


def test_manager_prompt_counts_customers_separately_from_managers(store):
    prompt = system_prompt(
        ask(store, "su1", "How many customer accounts are there?")[1]
    )

    assert "exactly 3 customer accounts in total (2 registered customers" in prompt
    assert "1 VIP customers), plus 1 store manager" in prompt
    assert "Store managers: su1 (Manager)" in prompt

def test_prompt_prices_use_catalogue_beyond_the_sample(store):
    prices = [11.99] * config.CHAT_MAX_BOOKS + [5.99, 5.99, 49.99]
    for n, price in enumerate(prices):
        store.save_book(
            {
                "book_id": f"sample{n}",
                "title": f"Sample Volume {n}",
                "author": "Sample Author",
                "category": "misc",
                "pub_date": "1900-01-01",
                "price": price,
            }
        )

    prompt = system_prompt(ask(store, None, "What are the cheapest books?")[1])

    assert "Lowest price: $5.99." in prompt
    assert "Highest price: $49.99." in prompt
    assert sum(line.startswith("- ") for line in prompt.splitlines()) == config.CHAT_MAX_BOOKS
