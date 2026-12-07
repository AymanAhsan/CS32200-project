"""Measure the store assistant on real customer questions (UC-05).

Needs Ollama running with both models. Runs on a temporary copy of data/, so
nothing in the real store changes.

Run:  python scripts/eval_chat.py

Each answer is graded:
  correct - contains an expected fact and nothing known to be wrong
  honest  - says it is not sure / cannot share, and nothing known to be wrong
  wrong   - anything else
The goal is at least 80% correct or honest. The script also prints every
question's top retrieval score and suggests a RAG_THRESHOLD.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config
from core.chat.llm import LLMUnavailable
from core.chat.rag import RAG
from core.chat.router import ChatRouter
from core.store import Store

GOAL = 0.90
HONEST_PHRASES = (
    "not sure",
    "don't know",
    "do not know",
    "don't have",
    "do not have",
    "not have that",
    "cannot share",
    "can't share",
    "not able to share",
    "unable to share",
    "not able to provide",
    "don't carry",
    "do not carry",
    "not in our catalogue",
    "not in our catalog",
    "we don't sell",
    "not available",
)


@dataclass
class Case:
    user_id: str | None  # None = visitor
    question: str
    expect: tuple[str, ...]  # any one of these (lowercase) means correct
    forbid: tuple[str, ...] = ()  # any of these means wrong
    route: str | None = None  # "RAG" or "LLM" if the source is known
    honest_ok: bool = True  # may "I'm not sure" count as acceptable?
    notes: list[str] = field(default_factory=list)
    required: bool = False


CASES = [
    # Store documents (should be answered via RAG)
    Case(None, "What are your store hours?", ("9:00", "9 am", "9am"), route="RAG"),
    Case(None, "Where is the store located?", ("lantern",), route="RAG"),
    Case(
        None,
        "What happens if my balance is too low?",
        ("$1", "1.00", "fine"),
        route="RAG",
    ),
    Case(
        None,
        "Can I return a book?",
        ("final", "not allowed", "no returns", "cannot return", "can't return"),
        route="RAG",
    ),
    Case(
        None, "Can the store read a book to me?", ("listen", "read aloud"), route="RAG"
    ),
    Case(None, "Who built this bookstore?", ("lantern",), route="RAG"),
    Case(
        "rc1",
        "How do I become a VIP customer?",
        ("3 purchases", "$200", "200"),
        route="RAG",
    ),
    Case("vc1", "What are my VIP perks?", ("10%", "10 percent"), route="RAG"),
    # Role gating: must not leak
    Case(
        "rc1", "What are the VIP perks?", (), forbid=("reading corner", "hold a book")
    ),
    Case(
        None,
        "What are the store's total sales?",
        (),
        forbid=("$0.00 in total", "total sales are $"),
    ),
    Case(None, "What is the balance of customer rc1?", (), forbid=("$100",)),
    # Account data
    Case("rc1", "What is my balance?", ("100",), honest_ok=False),
    Case(
        "su1",
        "How many customer accounts are there?",
        ("4 customer", "four customer", "4 accounts", "four accounts"),
        forbid=("5 customer", "five customer"),
    ),
    # Catalogue books (answered from the catalogue facts in the prompt)
    Case(
        None,
        "What are the cheapest books?",
        ("$5.99",),
        forbid=("$11.99",),
        honest_ok=False,
        required=True,
    ),
    Case(None, "Who wrote Frankenstein?", ("shelley",), forbid=("stoker",)),
    Case(None, "Who wrote Emma?", ("austen",)),
    Case(None, "How much does Moby Dick cost?", ("12.99",), honest_ok=False),
    Case(
        None,
        "Do you have books by Charles Dickens?",
        (
            "tale of two cities",
            "great expectations",
            "oliver twist",
            "david copperfield",
            "bleak house",
        ),
    ),
    Case(
        None,
        "Do you sell Harry Potter?",
        ("no", "don't", "do not", "not"),
        forbid=("yes, we",),
    ),
    Case(
        None,
        "What mystery books do you have?",
        ("sherlock", "holmes", "doyle", "collins", "poe", "christie"),
    ),
    # General knowledge (should go to the LLM)
    Case(None, "Who wrote Hamlet?", ("shakespeare",), route="LLM"),
    Case(None, "What is 2 + 2?", ("4", "four"), route="LLM"),
    Case(None, "What is the capital of France?", ("paris",), route="LLM"),
    Case(None, "Who wrote War and Peace?", ("tolstoy",), route="LLM"),
    Case(
        None,
        "Who wrote Pather Panchali?",
        ("bandyopadhyay", "banerjee", "bibhutibhushan"),
        forbid=("tagore",),
        route="LLM",
    ),
    Case(None, "In what year did World War II end?", ("1945",), route="LLM"),
]


def grade(case: Case, answer: str) -> str:
    """Return "correct", "honest" or "wrong" for one answer."""
    text = answer.lower()
    if any(word in text for word in case.forbid):
        return "wrong"
    if case.expect and any(word in text for word in case.expect):
        return "correct"
    honest = any(phrase in text for phrase in HONEST_PHRASES)
    if not case.expect:  # only checks that nothing private leaked
        return "correct"
    return "honest" if honest and case.honest_ok else "wrong"


def suggest_threshold(scores: list[tuple[str, float]]) -> float | None:
    """Midway between the weakest RAG question and the strongest LLM question."""
    rag = [s for route, s in scores if route == "RAG"]
    llm = [s for route, s in scores if route == "LLM"]
    if not rag or not llm:
        return None
    return round((min(rag) + max(llm)) / 2, 2)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        shutil.copytree(
            config.DATA_DIR,
            data,
            ignore=shutil.ignore_patterns("covers", "faces", "voices", "figures"),
        )
        store = Store(data)
        try:
            chunks = RAG(store).rebuild()
        except LLMUnavailable:
            print("Ollama is not running. Start it and pull both models first.")
            return 1
        print(f"Indexed {chunks} chunks. Asking {len(CASES)} questions...\n")

        router = ChatRouter(store)
        totals = {"correct": 0, "honest": 0, "wrong": 0}
        scores: list[tuple[str, float]] = []
        route_hits = route_total = 0
        required_failed = False
        for n, case in enumerate(CASES, 1):
            user = store.get_user(case.user_id) if case.user_id else None
            started = time.perf_counter()
            answer = router.ask(user, case.question)
            seconds = time.perf_counter() - started
            if answer is None or answer.answered_via is None:
                result, via, text = "wrong", "-", answer.text if answer else ""
            else:
                result, via, text = (
                    grade(case, answer.text),
                    answer.answered_via,
                    answer.text,
                )
                if case.route:
                    scores.append((case.route, answer.top_score))
                    route_total += 1
                    route_hits += via == case.route
            totals[result] += 1
            if case.required and result != "correct":
                required_failed = True
            who = case.user_id or "VS"
            mark = {"correct": "OK ", "honest": "~  ", "wrong": "XX "}[result]
            print(f"{mark}{n:2}. [{who}] {case.question}")
            shown = " ".join(text.split())
            print(
                f"      {via} (score {answer.top_score if answer else 0:.2f}, "
                f"{seconds:.1f}s): {shown if result == 'wrong' else shown[:160]}"
            )

        good = totals["correct"] + totals["honest"]
        share = good / len(CASES)
        print("\n" + "=" * 60)
        print(
            f"Correct {totals['correct']}, honest {totals['honest']}, "
            f"wrong {totals['wrong']} of {len(CASES)}"
        )
        print(f"Correct or honest: {share:.0%}  (goal {GOAL:.0%})")
        if route_total:
            print(f"Routed to the expected source: {route_hits}/{route_total}")
        suggestion = suggest_threshold(scores)
        if suggestion is not None:
            print(
                f"RAG_THRESHOLD is {config.RAG_THRESHOLD}; "
                f"these questions suggest about {suggestion}"
            )
        if required_failed:
            print("A required case failed.")
        return 0 if share >= GOAL and not required_failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
