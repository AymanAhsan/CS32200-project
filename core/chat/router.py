"""Answer a store-assistant question (UC-05).

1. ``Store.load_context`` decides what the asker's role may see. Nothing else
   about accounts, orders or finances ever reaches the prompt, so access control
   is enforced in code, not by the LLM.
2. The question is matched against the store documents the role may read.
   If the best match scores at least ``RAG_THRESHOLD`` the answer is built from
   those chunks and labelled as RAG; otherwise the LLM answers on its own.
3. The answer is saved with ``Store.save_chat`` and returned with its label.
"""

import logging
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
INDEX_MISSING = (
    "Store documents are not indexed, so this answer does not use them. "
    "Run `python -m core.chat.rag` to index them."
)
INSTRUCTIONS = (
    "You are the store assistant for the Smart Bookstore, an online bookstore "
    "of public-domain classics. Answer in a few friendly sentences.\n"
    "The person asking is a {role}.\n"
    "Use only the information below for anything about this store, its "
    "accounts, orders or finances. If a question needs store information that "
    "is not below, say you cannot share it with this type of account; never "
    "guess or invent it. General questions about books and authors can be "
    "answered from your own knowledge."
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
    label: str = ""  # RAG_LABEL, LLM_LABEL, or "" when the assistant is down
    answered_via: str | None = None  # "RAG" | "LLM" | None
    top_score: float = 0.0
    sources: list[str] = field(default_factory=list)  # titles of the documents used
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
            text = self.llm.generate(question, system=build_prompt(context, used))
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


# --- Prompt -------------------------------------------------------------------


def build_prompt(context: dict[str, Any], hits: list[Retrieved]) -> str:
    """System instructions plus only the facts this role may see."""
    role = context["role"]
    books = {b.book_id: b for b in context.get("books", [])}
    parts = [INSTRUCTIONS.format(role=ROLE_NAMES[role])]
    if hits:
        parts.append(
            "STORE DOCUMENTS (answer from these):\n"
            + "\n".join(f"[{h.title}] {h.text}" for h in hits)
        )
    if books:
        parts.append(
            "CATALOGUE:\n"
            + "\n".join(
                f"- {b.title} by {b.author} ({b.category}, ${b.price:,.2f})"
                for b in books.values()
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
        parts.append(
            "ALL ACCOUNTS:\n"
            + (
                "\n".join(
                    f"- {u.user_id} ({u.name}): {u.role}"
                    + (
                        f", {u.status}, balance ${u.balance:,.2f}, "
                        f"warnings {u.warnings}"
                        if isinstance(u, m.RegisteredCustomer)
                        else ""
                    )
                    for u in users
                )
                or "none"
            )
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
