"""The Ollama wrapper, tested with a fake client so no server is needed."""

import httpx
import numpy as np
import ollama
import pytest

from core import config
from core.chat.llm import LLM, UNAVAILABLE, LLMUnavailable


class FakeClient:
    def __init__(self, answer="Hello!", embeddings=None, error=None):
        self.answer = answer
        self.embeddings = embeddings
        self.error = error
        self.calls = []

    def chat(self, model, messages, options=None, keep_alive=None):
        self.calls.append(("chat", model, messages))
        self.options = options
        if self.error:
            raise self.error
        return {"message": {"role": "assistant", "content": self.answer}}

    def embed(self, model, input, keep_alive=None):
        self.calls.append(("embed", model, input))
        if self.error:
            raise self.error
        if self.embeddings is not None:
            return {"embeddings": self.embeddings}
        return {"embeddings": [[float(len(text)), 1.0] for text in input]}


def test_generate_sends_system_and_user_messages_to_the_chat_model():
    client = FakeClient(answer="  The store opens at 9.  ")
    answer = LLM(client).generate("When do you open?", system="Be brief.")

    assert answer == "The store opens at 9."
    _, model, messages = client.calls[0]
    assert model == config.LLM_MODEL
    assert messages == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "When do you open?"},
    ]


def test_generate_without_system_sends_only_the_question():
    client = FakeClient()
    LLM(client).generate("Hi")

    assert client.calls[0][2] == [{"role": "user", "content": "Hi"}]


@pytest.mark.parametrize("prompt", ["", "   ", None])
def test_empty_prompt_is_rejected_without_calling_ollama(prompt):
    client = FakeClient()
    with pytest.raises(ValueError):
        LLM(client).generate(prompt)
    assert client.calls == []


@pytest.mark.parametrize(
    "error",
    [
        ConnectionError("Failed to connect to Ollama"),
        httpx.ReadTimeout("timed out"),
        ollama.ResponseError("model 'llama3.2:3b' not found", 404),
        TimeoutError(),
    ],
)
def test_ollama_down_timeout_or_missing_model_is_unavailable(error):
    with pytest.raises(LLMUnavailable) as raised:
        LLM(FakeClient(error=error)).generate("Hi")

    assert str(raised.value) == UNAVAILABLE
    assert raised.value.detail


def test_empty_or_malformed_answer_is_unavailable():
    with pytest.raises(LLMUnavailable):
        LLM(FakeClient(answer="   ")).generate("Hi")

    class Broken(FakeClient):
        def chat(self, model, messages, options=None, keep_alive=None):
            return {"nothing": "here"}

    with pytest.raises(LLMUnavailable):
        LLM(Broken()).generate("Hi")


def test_embed_returns_one_float32_row_per_text_with_the_embed_model():
    client = FakeClient()
    vectors = LLM(client).embed(["a", "bbb"])

    assert vectors.dtype == np.float32
    assert vectors.tolist() == [[1.0, 1.0], [3.0, 1.0]]
    assert client.calls[0][1] == config.EMBED_MODEL


def test_embed_accepts_a_single_string():
    assert LLM(FakeClient()).embed("abcd").shape == (1, 2)


def test_embed_of_nothing_does_not_call_ollama():
    client = FakeClient()
    assert LLM(client).embed([]).shape == (0, 0)
    assert client.calls == []


def test_embed_failures_are_unavailable():
    with pytest.raises(LLMUnavailable):
        LLM(FakeClient(error=ConnectionError())).embed(["a"])
    with pytest.raises(LLMUnavailable):
        LLM(FakeClient(embeddings=[[1.0, 2.0]])).embed(["a", "b"])


def test_no_server_is_contacted_until_first_use():
    llm = LLM()
    assert llm._client is None


def test_answers_use_the_configured_temperature():
    client = FakeClient()
    LLM(client).generate("Hi")
    assert client.options == {"temperature": config.LLM_TEMPERATURE}


def test_models_stay_loaded_between_questions():
    seen = {}

    class Recording(FakeClient):
        def chat(self, model, messages, options=None, keep_alive=None):
            seen["chat"] = keep_alive
            return super().chat(model, messages, options)

        def embed(self, model, input, keep_alive=None):
            seen["embed"] = keep_alive
            return super().embed(model, input)

    llm = LLM(Recording())
    llm.generate("Hi")
    llm.embed("Hi")
    assert seen == {"chat": config.LLM_KEEP_ALIVE, "embed": config.LLM_KEEP_ALIVE}
