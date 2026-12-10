"""Answer a store-assistant question (UC-05).

1. ``Store.load_context`` decides what the asker's role may see. Nothing else
   about accounts, orders or finances ever reaches the prompt, so access control
   is enforced in code, not by the LLM.
2. Author questions with an exact catalogue title are answered from that entry.
   Other questions are matched against the store documents the role may read.
   If the best match scores at least ``RAG_THRESHOLD`` the answer is built from
   those chunks and labelled as RAG; otherwise the LLM answers on its own.
3. The answer is saved with ``Store.save_chat`` and returned with its label.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from core import config
from core import models as m
from core.chat.llm import LLM, LLMUnavailable
from core.chat.rag import RAG, RAGIndexError, Retrieved
from core.store import Store

log = logging.getLogger(__name__)

RAG_LABEL = "(answered via RAG from local store documents)"
LLM_LABEL = "(answered by the LLM, not from local documents)"
CATALOGUE_LABEL = "(answered from the catalogue)"
INDEX_MISSING = (
    "Store documents are not indexed, so this answer does not use them. "
    "Run `python -m core.chat.rag` to index them."
)
INSTRUCTIONS = (
    "You are the store assistant for the Smart Bookstore, an online bookstore "
    "of public-domain classics. The person asking is a {role}.\n"
    "Rules:\n"
    "1. For anything about this store, its books, prices, accounts, orders or "
    "finances, use ONLY the information below, and include the exact amounts, "
    "times and limits it gives. If it is not below, say you do not have that "
    "information. Never invent books, prices, hours or policies.\n"
    "2. Only say the store sells a book if it is listed below.\n"
    "3. Answer general-knowledge questions (well-known authors, maths, "
    "geography, history) normally from your own knowledge. Only for an obscure "
    'fact you do not actually know, say "I\'m not sure" instead of guessing.\n'
    "4. Answer in one to three short, friendly sentences."
)
ROLE_NAMES = {
    m.VS: "visitor without an account",
    m.RC: "registered customer",
    m.VC: "VIP customer",
    m.SU: "store manager",
}


@dataclass
class Answer:
    text: str
    label: str = ""
    answered_via: str | None = None  # CATALOGUE | RAG | LLM
    top_score: float = 0.0
    sources: list[str] = field(default_factory=list)
    notice: str | None = None  # a problem worth showing beside the answer


class ChatRouter:
    def __init__(
        self, store: Store, llm: LLM | None = None, rag: RAG | None = None
    ) -> None:
        self.store = store
        self.llm = llm or LLM()
        self.rag = rag or RAG(store, self.llm)

    def ask(self, user: m.User | None, question: str) -> Answer | None:
        """Answer one question. An empty question is ignored (returns None)."""
        question = (question or "").strip()
        if not question:
            return None
        context = self.store.load_context(user)
        role = context["role"]
        book = catalogue_author_match(question, context.get("books", []))
        if book is not None:
            text = f"The author of {book.title} is {book.author}."
            self.store.save_chat(
                m.ChatMessage(
                    user_id=user.user_id if user else None,
                    role_at_time=role,
                    question=question,
                    answer=text,
                    answered_via="CATALOGUE",
                    catalogue_book_id=book.book_id,
                )
            )
            return Answer(
                text=text,
                label=CATALOGUE_LABEL,
                answered_via="CATALOGUE",
                sources=[book.title],
            )

        notice = None
        try:
            hits = self.rag.retrieve(question, context["documents"])
        except RAGIndexError as error:
            log.warning("RAG index unusable: %s", error)
            hits, notice = [], INDEX_MISSING
        except LLMUnavailable as error:
            log.warning("Embedding failed: %s", error.detail)
            return Answer(str(error))

        top_score = hits[0].score if hits else 0.0
        use_rag = top_score >= config.RAG_THRESHOLD
        used = hits if use_rag else []
        try:
            text = self.llm.generate(
                question, system=build_prompt(context, used, question)
            )
        except LLMUnavailable as error:
            log.warning("Generation failed: %s", error.detail)
            return Answer(str(error))

        via = "RAG" if use_rag else "LLM"
        self.store.save_chat(
            m.ChatMessage(
                user_id=user.user_id if user else None,
                role_at_time=role,
                question=question,
                answer=text,
                answered_via=via,
                top_score=round(top_score, 4),
                retrieved=[
                    {
                        "doc_id": h.doc_id,
                        "chunk_no": h.chunk_no,
                        "similarity": round(h.score, 4),
                    }
                    for h in hits
                ],
                model_id=self.llm.chat_model,
            )
        )
        return Answer(
            text=text,
            label=RAG_LABEL if use_rag else LLM_LABEL,
            answered_via=via,
            top_score=top_score,
            sources=list(dict.fromkeys(h.title for h in used)),
            notice=notice,
        )


def catalogue_author_match(question: str, books: list[m.Book]) -> m.Book | None:
    """Find a single catalogue entry for a direct author question."""
    match = re.fullmatch(
        r"(?:who\s+wrote|(?:who\s+is|who['’]?s|whose)\s+the\s+author\s+of"
        r"|(?:the\s+)?author\s+of)\s+(.+)",
        question,
        re.IGNORECASE,
    )
    if match is None:
        return None
    title_words = re.findall(r"\w+", match[1].casefold())
    matches = [
        book for book in books if re.findall(r"\w+", book.title.casefold()) == title_words
    ]
    return matches[0] if len(matches) == 1 and matches[0].author.strip() else None


# --- Prompt -------------------------------------------------------------------


def build_prompt(
    context: dict[str, Any], hits: list[Retrieved], question: str = ""
) -> str:
    """System instructions plus only the facts this role may see.

    Only catalogue books that relate to the question are included, so the
    prompt stays short enough for a laptop CPU to answer quickly.
    """
    role = context["role"]
    books = {b.book_id: b for b in context.get("books", [])}
    parts = [INSTRUCTIONS.format(role=ROLE_NAMES[role])]
    if hits:
        parts.append(
            "STORE DOCUMENTS (answer from these):\n"
            + "\n".join(f"[{h.title}] {h.text}" for h in hits)
        )
    if books:
        if re.search(
            r"\b(?:(?:cheapest|least expensive|most expensive|priciest) books?"
            r"|(?:lowest|highest|minimum|maximum) (?:book )?prices?)\b",
            question,
            re.IGNORECASE,
        ):
            cheapest = min(books.values(), key=lambda book: book.price)
            most_expensive = max(books.values(), key=lambda book: book.price)
            parts.append(
                "FULL CATALOGUE PRICES:\n"
                f"Lowest price: ${cheapest.price:,.2f}. "
                f"Example at that price: {cheapest.title}.\n"
                f"Highest price: ${most_expensive.price:,.2f}. "
                f"Example at that price: {most_expensive.title}."
            )
        related = relevant_books(question, list(books.values()))
        heading = (
            f"CATALOGUE ({len(books)} books in total; those related to the "
            "question are listed):"
            if related
            else f"CATALOGUE ({len(books)} books in total; a few examples):"
        )
        shown = related or list(books.values())[: config.CHAT_MAX_BOOKS]
        parts.append(
            heading
            + "\n"
            + "\n".join(
                f"- {b.title} by {b.author} ({b.category}, ${b.price:,.2f})"
                + (f"; subjects: {b.description[:80]}" if b.description else "")
                for b in shown
            )
        )
    account = context.get("account")
    if account is not None:
        parts.append(
            "THE ASKER'S ACCOUNT:\n"
            f"- name {account.name}, user id {account.user_id}, "
            f"{ROLE_NAMES[account.role]}, status {account.status}\n"
            f"- balance ${account.balance:,.2f}, warnings {account.warnings}, "
            f"purchases {account.purchase_count}, "
            f"total paid ${account.amount_paid:,.2f}"
        )
    if role in (m.RC, m.VC):
        parts.append(
            "THE ASKER'S ORDERS:\n" + _orders(context.get("orders", []), books)
        )
    if role == m.SU:
        users = context.get("users", [])
        customers = [u for u in users if isinstance(u, m.RegisteredCustomer)]
        vips = [u for u in customers if u.role == m.VC]
        managers = [u for u in users if not isinstance(u, m.RegisteredCustomer)]
        parts.append(
            f"ALL ACCOUNTS: there are exactly {len(customers)} customer accounts "
            f"in total ({len(customers) - len(vips)} registered customers and "
            f"{len(vips)} VIP customers), plus {len(managers)} store manager "
            "account(s), which are not customers.\n"
            "Customers:\n"
            + (
                "\n".join(
                    f"- {u.user_id} ({u.name}): {u.role}, {u.status}, "
                    f"balance ${u.balance:,.2f}, warnings {u.warnings}"
                    for u in customers
                )
                or "none"
            )
            + "\nStore managers: "
            + (", ".join(f"{u.user_id} ({u.name})" for u in managers) or "none")
        )
        parts.append("ALL ORDERS:\n" + _orders(context.get("orders", []), books))
        lists = context.get("lists")
        if lists is not None:
            parts.append(
                "BOOK LISTS:\n"
                f"- no-order list: {_titles(lists.no_order, books)}\n"
                f"- to-order list: {_titles(lists.to_order, books)}"
            )
        finance = context.get("finance")
        if finance is not None:
            parts.append(
                "FINANCE SUMMARY:\n"
                f"- total sales ${finance.total_sales:,.2f}, "
                f"orders {finance.order_count}, "
                f"fines collected ${finance.fines_collected:,.2f}"
            )
    return "\n\n".join(parts)


_STOPWORDS = frozenset(
    [
        "the",
        "and",
        "for",
        "you",
        "your",
        "are",
        "what",
        "who",
        "how",
        "did",
        "does",
        "have",
        "has",
        "with",
        "from",
        "this",
        "that",
        "any",
        "about",
        "book",
        "books",
        "store",
        "wrote",
        "write",
        "written",
        "sell",
        "sold",
        "buy",
        "cost",
        "much",
        "price",
        "available",
        "stock",
        "carry",
    ]
)


def _words(text: str) -> set[str]:
    return {
        w
        for w in re.findall(r"[a-z0-9]+", text.lower())
        if len(w) >= 3 and w not in _STOPWORDS
    }


def relevant_books(
    question: str, books: list[m.Book], limit: int = config.CHAT_MAX_BOOKS
) -> list[m.Book]:
    """Books whose title, author or category shares words with the question."""
    wanted = _words(question)
    if not wanted:
        return []
    scored = []
    for book in books:
        overlap = len(wanted & _words(f"{book.title} {book.author} {book.category}"))
        if overlap:
            scored.append((overlap, book))
    scored.sort(key=lambda pair: -pair[0])
    return [book for _, book in scored[:limit]]


def _orders(orders: list[m.Order], books: dict[str, m.Book]) -> str:
    if not orders:
        return "none"
    return "\n".join(
        f"- {o.time:%Y-%m-%d}"
        + (f" by {o.user_id}" if o.user_id else "")
        + f": {_titles(o.book_ids, books)}; paid ${o.amount_paid:,.2f}"
        + (f", fine ${o.fine:,.2f}" if o.fine else "")
        for o in orders
    )


def _titles(book_ids: list[str], books: dict[str, m.Book]) -> str:
    if not book_ids:
        return "empty"
    return ", ".join(books[i].title if i in books else i for i in book_ids)
