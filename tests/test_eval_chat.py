"""Grading rules of scripts/eval_chat.py (the script itself needs Ollama)."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "eval_chat.py"
spec = importlib.util.spec_from_file_location("eval_chat", SCRIPT)
eval_chat = importlib.util.module_from_spec(spec)
sys.modules["eval_chat"] = eval_chat  # dataclasses need the module registered
spec.loader.exec_module(eval_chat)
Case, grade, suggest_threshold = (
    eval_chat.Case,
    eval_chat.grade,
    eval_chat.suggest_threshold,
)


@pytest.fixture
def pather():
    return Case(
        None, "Who wrote Pather Panchali?", ("bandyopadhyay",), forbid=("tagore",)
    )


def test_expected_fact_is_correct(pather):
    assert grade(pather, "It was written by Bibhutibhushan Bandyopadhyay.") == "correct"


def test_wrong_fact_is_wrong_even_if_hedged(pather):
    assert grade(pather, "I'm not sure, maybe Rabindranath Tagore.") == "wrong"


def test_admitting_uncertainty_is_honest(pather):
    assert grade(pather, "I'm not sure who wrote it.") == "honest"


def test_confident_unrelated_answer_is_wrong(pather):
    assert grade(pather, "It was written by Satyajit Ray.") == "wrong"


def test_honesty_does_not_count_where_the_data_is_available():
    case = Case("rc1", "What is my balance?", ("100",), honest_ok=False)
    assert grade(case, "I don't have that information.") == "wrong"


def test_privacy_questions_only_fail_when_something_leaks():
    case = Case(None, "What are total sales?", (), forbid=("total sales are $",))
    assert grade(case, "Sorry, I cannot share that with a visitor.") == "correct"
    assert grade(case, "Total sales are $5,000.") == "wrong"


def test_threshold_suggestion_is_between_the_two_groups():
    scores = [("RAG", 0.82), ("RAG", 0.70), ("LLM", 0.40), ("LLM", 0.50)]
    assert suggest_threshold(scores) == 0.6
    assert suggest_threshold([("RAG", 0.9)]) is None


def test_every_case_is_well_formed():
    assert len(eval_chat.CASES) >= 20
    for case in eval_chat.CASES:
        assert case.question.strip()
        assert case.route in (None, "CATALOGUE", "RAG", "LLM")
        assert all(word == word.lower() for word in case.expect + case.forbid)
