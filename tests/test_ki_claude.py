"""The Claude path of pipeline/ki.py, answered by a fake Claude API.

Why these tests exist: on 26.11.2026 the pipeline moved from OpenAI to
Claude (Dafina's decision; paid from the API credit of the Claude Max
plan). Before that, the Claude path of ki.py had never run against the
current models and had three faults:

- it returned `content[0].text`. Claude Haiku 5.5 and Sonnet 5.5 think
  by default, so the first block is often a "thinking" block - the call
  crashed (proven offline on 23.11.2026);
- an API error came out as an SDK exception instead of the
  "<provider> antwortet mit <status>" message that pipeline/ki_fehler.py
  reads - so an empty credit balance would not stop a run;
- nothing counted tokens, so no tool could report what a run cost.

The fake answers through the real SDK (httpx MockTransport): the request
we send and the response we parse are the real wire format, nothing is
sent over the network, and nothing costs money.
"""
import json
import threading

import anthropic
import httpx
import pytest

from pipeline.ki import KI
from pipeline.ki_fehler import ist_infrastruktur_fehler
from tests.fakes import FakeResponse, FakeSession

THINKING = {"type": "thinking", "thinking": "", "signature": "sig-test"}


def text(value):
    return {"type": "text", "text": value}


def message(content, stop_reason="end_turn", usage=None,
            model="claude-haiku-5-5", stop_details=None):
    """A Messages API response body, as the Claude API sends it."""
    return {
        "id": "msg_test", "type": "message", "role": "assistant",
        "model": model, "content": content,
        "stop_reason": stop_reason, "stop_sequence": None,
        "stop_details": stop_details,
        "usage": usage or {"input_tokens": 1200, "output_tokens": 340},
    }


def api_error(error_type, text_):
    return {"type": "error", "error": {"type": error_type, "message": text_}}


class FakeClaude:
    """Answers like the Claude API and keeps every request it received.

    One answer is reused for every request; several are used in order.
    """

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request):
        with self._lock:
            self.requests.append(request)
            status, body = (self.answers[0] if len(self.answers) == 1
                            else self.answers.pop(0))
        return httpx.Response(status, json=body)

    def body(self, number=0):
        return json.loads(self.requests[number].content)


def only(monkeypatch, **env):
    for key in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
                "KI_MODELL", "KI_EFFORT"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def claude_ki(monkeypatch, fake, model="claude-haiku-5-5", **kwargs):
    """A KI on the Claude path whose client talks to `fake`."""
    only(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test", KI_MODELL=model)
    ki = KI(**kwargs)
    ki.client = anthropic.Anthropic(
        api_key="sk-ant-test", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(fake)))
    return ki


# ------------------------------------------------------- reading the answer

def test_the_answer_after_a_thinking_block_is_read(monkeypatch):
    """The bug of 23.11.2026: the first block is the thinking, not the
    answer. ki.py must take the text block wherever it is."""
    fake = FakeClaude((200, message([THINKING, text('{"personen": []}')])))
    ki = claude_ki(monkeypatch, fake)

    assert ki.frage("Lies das Impressum.", "...") == '{"personen": []}'


def test_the_request_leaves_room_for_thinking(monkeypatch):
    """Thinking tokens count against max_tokens: 4000 (the chat path)
    would cut answers off. Haiku has no refusal fallback, so no beta."""
    fake = FakeClaude((200, message([text("ok")])))
    ki = claude_ki(monkeypatch, fake)
    ki.frage("Du liest Impressum-Seiten.", "Seite: ...")

    body = fake.body()
    assert body["model"] == "claude-haiku-5-5"
    assert body["max_tokens"] == 16000
    assert body["system"] == "Du liest Impressum-Seiten."
    assert body["messages"] == [{"role": "user", "content": "Seite: ..."}]
    assert "fallbacks" not in body
    assert "output_config" not in body, "no effort set: the model decides"
    assert "anthropic-beta" not in fake.requests[0].headers


def test_sonnet_requests_carry_the_server_side_fallback(monkeypatch):
    """Anthropic's guidance for Sonnet 5.5: if a safety classifier declines
    a request, the API re-runs it on a fallback model in the same call."""
    usage = {"input_tokens": 1500, "output_tokens": 400, "iterations": [
        {"type": "message", "model": "claude-sonnet-5-5",
         "input_tokens": 700, "output_tokens": 0,
         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        {"type": "fallback_message", "model": "claude-sonnet-5",
         "input_tokens": 800, "output_tokens": 400,
         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}]}
    fake = FakeClaude((200, message([text("ok")], usage=usage,
                                    model="claude-sonnet-5")))
    ki = claude_ki(monkeypatch, fake, model="claude-sonnet-5-5")

    assert ki.frage("s", "p") == "ok"
    assert fake.body()["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in \
        fake.requests[0].headers["anthropic-beta"]
    assert ki.fallback_answers == 1, "the report must show it happened"


def test_effort_is_sent_only_when_it_is_set(monkeypatch):
    fake = FakeClaude((200, message([text("ok")])))
    ki = claude_ki(monkeypatch, fake, effort="low")
    ki.frage("s", "p")
    assert fake.body()["output_config"] == {"effort": "low"}


def test_an_unknown_effort_stops_at_construction(monkeypatch):
    """A wrong value would make EVERY request fail with a 400 that
    ki_fehler does not treat as fatal - so it must stop before the run."""
    only(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test",
         KI_MODELL="claude-haiku-5-5", KI_EFFORT="fast")
    with pytest.raises(RuntimeError, match="KI_EFFORT"):
        KI()


# ------------------------------------------- answers that must not pass

def test_a_cut_off_answer_raises_a_clear_error(monkeypatch):
    fake = FakeClaude((200, message([THINKING], stop_reason="max_tokens")))
    ki = claude_ki(monkeypatch, fake)
    with pytest.raises(RuntimeError, match="cut off"):
        ki.frage("s", "p")


def test_a_refusal_raises_a_clear_error(monkeypatch):
    fake = FakeClaude((200, message(
        [], stop_reason="refusal",
        stop_details={"type": "refusal", "category": "cyber",
                      "explanation": "test"})))
    ki = claude_ki(monkeypatch, fake)
    with pytest.raises(RuntimeError, match="declined.*cyber"):
        ki.frage("s", "p")


def test_an_answer_without_text_raises(monkeypatch):
    fake = FakeClaude((200, message([THINKING])))
    ki = claude_ki(monkeypatch, fake)
    with pytest.raises(RuntimeError, match="no text"):
        ki.frage("s", "p")


def test_one_bad_answer_is_a_single_glitch_not_a_stop(monkeypatch):
    """A cut-off answer hits one firm; the run may go on."""
    fake = FakeClaude((200, message([THINKING], stop_reason="max_tokens")))
    ki = claude_ki(monkeypatch, fake)
    with pytest.raises(RuntimeError) as error:
        ki.frage("s", "p")
    assert ist_infrastruktur_fehler(error.value)[0] is False


# ---------------------------------------------- errors that stop a run

@pytest.mark.parametrize("status, error_type, message_text", [
    (400, "invalid_request_error",
     "Your credit balance is too low to access the Anthropic API. Please "
     "go to Plans & Billing to upgrade or purchase credits."),
    (401, "authentication_error", "invalid x-api-key"),
    (404, "not_found_error", "model: claude-haiku-9"),
])
def test_credit_key_and_model_problems_stop_the_run(
        monkeypatch, status, error_type, message_text):
    """When the free Max credit is used up, every further request fails.
    The error must look like the OpenAI one, so ki_fehler stops the run
    instead of saving 'no decision maker' for every remaining firm."""
    fake = FakeClaude((status, api_error(error_type, message_text)))
    ki = claude_ki(monkeypatch, fake)
    with pytest.raises(RuntimeError, match=f"Anthropic antwortet mit {status}") \
            as error:
        ki.frage("s", "p")
    infrastructure, reason = ist_infrastruktur_fehler(error.value)
    assert infrastructure, f"must stop the run: {error.value}"
    assert reason


def test_overload_is_a_single_glitch(monkeypatch):
    """529 is retried by the SDK; if it still fails, one firm misses an
    answer - the run goes on (same rule as for OpenAI, ki_fehler.py)."""
    fake = FakeClaude((529, api_error("overloaded_error", "Overloaded")))
    ki = claude_ki(monkeypatch, fake)
    with pytest.raises(RuntimeError, match="Anthropic antwortet mit 529") \
            as error:
        ki.frage("s", "p")
    assert ist_infrastruktur_fehler(error.value)[0] is False


def test_the_real_client_retries_and_has_a_timeout(monkeypatch):
    """Retries ride out a short rate limit; the timeout keeps a hanging
    connection from parking a worker thread for an hour."""
    only(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test",
         KI_MODELL="claude-haiku-5-5")
    ki = KI()
    assert ki.client.max_retries == 5
    assert ki.client.timeout == 180.0


# ------------------------------------------------------- counting the cost

def test_tokens_are_counted_and_priced_at_the_model_price(monkeypatch):
    fake = FakeClaude(
        (200, message([text("a")],
                      usage={"input_tokens": 1200, "output_tokens": 340})),
        (200, message([text("b")],
                      usage={"input_tokens": 800, "output_tokens": 100})))
    ki = claude_ki(monkeypatch, fake)
    ki.frage("s", "p")
    ki.frage("s", "p")

    assert (ki.calls, ki.input_tokens, ki.output_tokens) == (2, 2000, 440)
    # Haiku 5.5: 0.10 $ in, 0.50 $ out per million tokens
    assert ki.cost_usd() == pytest.approx(2000 / 1e6 * 0.10 + 440 / 1e6 * 0.50)


def test_counting_stays_exact_with_parallel_threads(monkeypatch):
    """The zone tool asks from 8 threads at once; no count may get lost."""
    fake = FakeClaude((200, message([text("ok")],
                                    usage={"input_tokens": 1000,
                                           "output_tokens": 10})))
    ki = claude_ki(monkeypatch, fake)

    def ask_25_times():
        for _ in range(25):
            ki.frage("s", "p")

    threads = [threading.Thread(target=ask_25_times) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert (ki.calls, ki.input_tokens, ki.output_tokens) == \
        (200, 200_000, 2_000)


def test_the_chat_path_counts_tokens_too(monkeypatch):
    """OpenAI stays as the way back - its cost must be counted the same."""
    only(monkeypatch, OPENAI_API_KEY="oa-test", KI_MODELL="gpt-4.1-mini")
    session = FakeSession([FakeResponse(200, {
        "choices": [{"message": {"content": "x"}}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 50}})])
    ki = KI(session=session)
    ki.frage("s", "p")

    assert (ki.calls, ki.input_tokens, ki.output_tokens) == (1, 1000, 50)
    assert ki.cost_usd() == pytest.approx(1000 / 1e6 * 0.40 + 50 / 1e6 * 1.60)


def test_a_model_without_a_known_price_has_no_cost(monkeypatch):
    """Better 'unknown' in the report than a wrong number."""
    fake = FakeClaude((200, message([text("ok")], model="claude-opus-4-8")))
    ki = claude_ki(monkeypatch, fake, model="claude-opus-4-8")
    ki.frage("s", "p")
    assert ki.calls == 1
    assert ki.cost_usd() is None
