"""Reacher: asked only about addresses that cannot exist, until Dafina says
otherwise.

Reacher finds out whether a mailbox exists by talking to its mail server.
Until three things are settled - the licence for commercial use, a server
with port 25 and reverse DNS, and Dafina's word - no real mail server may
be asked (phase 1 plan, 15.12.2026). lead_engine/reacher.py therefore
refuses every address outside ".invalid", a domain ending that is reserved
and can never exist (RFC 2606, RFC 6761). Reacher finds no mail server for
it and opens no connection.

No test here talks to Reacher: it is not open to this machine. The answer
below is the one the real service gave on 15.12.2026; the real call is
"python -m lead_engine.reacher selftest" inside the stack.
"""
import pytest
import requests

from lead_engine import reacher, settings

# What Reacher 0.11.11 answered for test@example.invalid on 15.12.2026
# (fields we do not read are left out).
ANSWER = {
    "input": "test@example.invalid",
    "is_reachable": "invalid",
    "mx": {"accepts_mail": False, "records": []},
    "smtp": {"can_connect_smtp": False, "is_catch_all": False,
             "is_deliverable": False, "is_disabled": False,
             "has_full_inbox": False},
    "syntax": {"address": "test@example.invalid",
               "domain": "example.invalid", "is_valid_syntax": True,
               "username": "test"},
    "debug": {"smtp": {"verif_method": {"type": "Skipped"}}},
}


class Answer:
    def __init__(self, body, status_code=200):
        self.body, self.status_code = body, status_code
        self.text = str(body)

    def json(self):
        if isinstance(self.body, str):
            raise ValueError("no JSON")
        return self.body


class Http:
    """Stands in for the network: notes what was asked, answers as told."""

    def __init__(self, answer=None, error=None):
        self.answer = Answer(ANSWER) if answer is None else answer
        self.error, self.asked = error, []

    def _answer(self, *what):
        self.asked.append(what)
        if self.error is not None:
            raise self.error
        return self.answer

    def post(self, url, json=None, timeout=None):
        return self._answer("POST", url, json)

    def get(self, url, timeout=None):
        return self._answer("GET", url)


def _settings(**values):
    environ = {"LEAD_ENGINE_DB_PASSWORD": "x",
               "LEAD_ENGINE_REACHER_URL": "http://reacher.invalid:8080"}
    environ.update({f"LEAD_ENGINE_{name.upper()}": value
                    for name, value in values.items()})
    return settings.load(environ=environ, env_file=None)


# ----------------------------------------------------------- the refusal

@pytest.mark.parametrize("address", [
    "hans.mueller@firma.de",
    "info@example.com",             # reserved too, but it exists in DNS
    "hans@example.invalid.de",      # ".invalid" in the middle is no excuse
    "hans@notinvalid",
    "hans@firma.test",              # some networks have a ".test" of their own
    "example.invalid",              # not an address
    "@example.invalid",
    "",
])
def test_an_address_that_could_exist_is_refused_before_anything_is_sent(
        address):
    http = Http()

    with pytest.raises(reacher.Refused):
        reacher.check(address, loaded=_settings(), http=http)

    assert http.asked == []


@pytest.mark.parametrize("address", ["test@example.invalid",
                                     "Hans.Mueller@Firma.INVALID",
                                     " test@example.invalid "])
def test_an_address_that_cannot_exist_is_passed_on(address):
    http = Http()

    reacher.check(address, loaded=_settings(), http=http)

    assert http.asked == [("POST", "http://reacher.invalid:8080/v1/check_email",
                           {"to_email": address.strip()})]


def test_the_refusal_is_lifted_only_by_the_switch():
    http = Http()

    reacher.check("hans.mueller@firma.de", http=http,
                  loaded=_settings(reacher_real_checks="1"))

    assert http.asked[0][2] == {"to_email": "hans.mueller@firma.de"}


def test_the_switch_is_off_unless_somebody_turns_it_on():
    assert _settings().reacher_real_checks is False


# ------------------------------------------------------------ the answer

def test_the_answer_of_reacher_is_handed_on():
    answer = reacher.check("test@example.invalid", loaded=_settings(),
                           http=Http())

    assert answer["address"] == "test@example.invalid"
    assert answer["status"] == "invalid"
    assert answer["raw"] == ANSWER


@pytest.mark.parametrize("http, says", [
    (Http(error=requests.ConnectionError("connection refused")),
     "not reachable"),
    (Http(error=requests.Timeout("read timed out")), "not reachable"),
    (Http(answer=Answer("too many requests", status_code=429)), "429"),
    (Http(answer=Answer("<html>bad gateway</html>")), "not understood"),
    (Http(answer=Answer({"error": "something else"})), "not understood"),
])
def test_reacher_not_answering_properly_is_an_error_of_its_own(http, says):
    # Never read as "invalid": an address would be thrown away because the
    # service had a bad moment.
    with pytest.raises(reacher.ReacherError, match=says):
        reacher.check("test@example.invalid", loaded=_settings(), http=http)


def test_the_version_is_asked_from_the_service():
    http = Http(answer=Answer({"version": "0.11.11"}))

    assert reacher.version(loaded=_settings(), http=http) == "0.11.11"
    assert http.asked == [("GET", "http://reacher.invalid:8080/version")]


def test_a_closed_port_is_reported_and_not_waited_for():
    closed = _settings(reacher_url="http://127.0.0.1:1")

    with pytest.raises(reacher.ReacherError, match="not reachable"):
        reacher.version(loaded=closed, timeout=3)


# ---------------------------------------------------------- the self-test

def test_the_self_test_asks_about_the_reserved_address_and_wants_invalid():
    http = Http()

    result = reacher.selftest(loaded=_settings(), http=http)

    assert http.asked[0][2] == {"to_email": "test@example.invalid"}
    assert result == {"address": "test@example.invalid", "status": "invalid",
                      "mail_servers": [], "smtp_step": "Skipped"}


@pytest.mark.parametrize("change, says", [
    ({"is_reachable": "safe"}, "expected invalid"),
    ({"is_reachable": "unknown"}, "expected invalid"),
    ({"mx": {"accepts_mail": True, "records": ["mail.example.invalid."]}},
     "mail server"),
])
def test_the_self_test_fails_when_the_answer_is_not_the_harmless_one(
        change, says):
    http = Http(answer=Answer({**ANSWER, **change}))

    with pytest.raises(reacher.ReacherError, match=says):
        reacher.selftest(loaded=_settings(), http=http)


def test_the_command_line_says_how_the_self_test_ended(capsys):
    assert reacher.main(["selftest"], loaded=_settings(), http=Http()) == 0
    assert '"status": "invalid"' in capsys.readouterr().out

    failing = Http(error=requests.ConnectionError("connection refused"))
    assert reacher.main(["selftest"], loaded=_settings(), http=failing) == 1
    assert "not reachable" in capsys.readouterr().err
