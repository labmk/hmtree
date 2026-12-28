# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""AI purposes, contract 1.6 §10, through HMC's gateway (contract 2.19, 2.20): `text.ask` governs
the bot, `vision.extract` reads a photograph before it, `none` turns each off with the tree intact.
No model is called: `llm._GATE` holds a stand-in for the `hmai` client and records what would have
been sent to `POST /_hmc/ai/run`.

Managed only (hmtree#163): the values are HMC's, read from its copy (`runtime`); they always
apply, the declared default until a household chooses."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

from backend import hmai, llm, mount, purposes, runtime

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402

ASK = {"backend": "ollama", "model": "qwen3:30b-a3b", "endpoint": "http://10.0.0.9:11434"}
EXTRACT = {"backend": "ollama", "model": "qwen2.5vl:7b", "endpoint": "http://10.0.0.9:11434"}
PNG = {"mime": "image/png", "data": base64.b64encode(b"\x89PNG not really").decode()}


def _u(path):
    return mount.BASE + path


def _hold(**values):
    """HMC's copy holds these settings (`runtime.use` is the suite's stand-in)."""
    runtime.STATE.settings.update(values)


PAGE = ('{"people": [{"id": "p1", "name": "Иван Петров", "born": "1901"},'
        ' {"id": "p2", "name": "Мария Петрова"}],'
        ' "links": [{"from": "p1", "to": "p2", "kind": "parent"}]}')


def _say(reply="Понял.", calls=()):
    return json.dumps({"reply": reply, "calls": list(calls)}, ensure_ascii=False)


class Gate:
    """The `hmai.Gateway` stand-in: answers from `script` (a list of outputs or exceptions, the
    last one repeating) and records every `run`: (purpose, job, rung, input)."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def run(self, purpose, input, job, rung="basic"):
        self.calls.append({"purpose": purpose, "job": job, "rung": rung, "input": input})
        out = self.script[min(len(self.calls), len(self.script)) - 1]
        if isinstance(out, Exception):
            raise out
        text = PAGE if purpose == "vision.extract" else out
        return {"output": text, "run": "r", "rung": rung, "model": "ollama/m", "usage": {"in": 1, "out": 1},
                "cost": None, "attempts": [], "skipped": [], "next": "advanced" if rung == "basic" else None}

    climb = hmai.Gateway.climb


@pytest.fixture
def gate():
    g = Gate(_say())
    llm._GATE[:] = [g]
    yield g
    llm._GATE[:] = []


# ----------------------------------------------------------------- contract

def test_document_declares_both_purposes(anon):
    doc = anon.get(_u("/.well-known/hm-app.json")).json()
    assert hc.validate(doc) == []
    assert doc["contract"] == "2.23" and doc["ai"] == {"purposes": ["text.ask", "vision.extract"], "gateway": True}


def test_settings_declare_one_purpose_setting_each(anon):
    doc = anon.get(_u("/.well-known/hm-app.json")).json()
    assert hc.settings_errors({"schema": "hm-settings/1", "settings": doc["settings"]}) == []
    purpose = {s["ref"]: s for s in doc["settings"] if s["type"] == "purpose"}
    assert set(purpose) == {"ai/text.ask", "ai/vision.extract"}
    assert purpose["ai/vision.extract"]["choices"] == ["ollama", "openai", "anthropic", "gemini"]
    assert not [s for s in doc["settings"] if s["type"] == "secret" or str(s.get("ref")).startswith("llm")], \
        "no provider key is the app's: HMC holds them"


def test_a_value_hmc_should_not_hold_falls_back_to_the_default():
    for bad in ("qwen3", {**ASK, "backend": "onnx"}, {**ASK, "colour": "red"},
                {**ASK, "endpoint": "ftp://x"}, {"backend": "mistral"}):
        _hold(ai_extract=bad)
        assert purposes.held("vision.extract") == purposes.PURPOSES["vision.extract"]["default"]
    assert purposes.normalise("text.ask", {"backend": "none"}) == \
        {"backend": "none", "model": None, "endpoint": None}


# ---------------------------------------------------------------- the chat

def test_a_call_sends_purpose_job_and_input_to_the_gateway(admin, gate):
    _hold(ai_ask=ASK)
    r = admin.post(_u("/api/chat"), json={"message": "Сколько детей у Ивана?",
                                          "history": [{"role": "user", "content": "привет"}]})
    assert r.json()["reply"] == "Понял."
    (c,) = gate.calls
    assert c["purpose"] == "text.ask" and c["rung"] == "basic"
    assert c["job"].startswith("chat:") and len(c["job"]) <= 128
    assert c["input"]["format"] == "json" and "find_people(query: string)" in c["input"]["system"]
    assert c["input"]["prompt"] == "user: привет\n\nuser: Сколько детей у Ивана?"
    assert "images" not in c["input"]


def test_the_same_question_is_the_same_job(admin, gate):
    for _ in range(2):
        admin.post(_u("/api/chat"), json={"message": "кто это?"})
    assert gate.calls[0]["job"] == gate.calls[1]["job"]


def test_a_proposal_is_parsed_from_the_json_and_stays_a_proposal(admin, gate):
    gate.script = [_say("Создаю.", [{"name": "add_person", "args": {"given": "Анна", "colour": "red"}}])]
    r = admin.post(_u("/api/chat"), json={"message": "родилась Анна"}).json()
    assert [(a["name"], a["args"]) for a in r["actions"]] == [("add_person", {"given": "Анна"})]


def test_a_search_is_answered_and_the_model_asked_again(admin, gate):
    gate.script = [_say("", [{"name": "find_people", "args": {"query": "Анна"}}]), _say("Нашла.")]
    r = admin.post(_u("/api/chat"), json={"message": "найди Анну"}).json()
    assert r["reply"] == "Нашла." and [c["purpose"] for c in gate.calls] == ["text.ask", "text.ask"]
    assert "Search results:" in gate.calls[1]["input"]["prompt"]


def test_an_answer_that_breaks_the_tool_rules_climbs_a_rung(admin, gate):
    """A call with a missing required argument fails the app's check, so the same job goes again
    one rung up (hmai.climb) and the second answer is the one used."""
    gate.script = [_say("x", [{"name": "add_person", "args": {}}]), _say("Хорошо.")]
    r = admin.post(_u("/api/chat"), json={"message": "привет"}).json()
    assert r["reply"] == "Хорошо."
    assert [c["rung"] for c in gate.calls] == ["basic", "next"]
    assert gate.calls[0]["job"] == gate.calls[1]["job"]


def test_a_ladder_that_gives_nothing_usable_says_so(admin, gate):
    gate.script = ["not json at all"]
    r = admin.post(_u("/api/chat"), json={"message": "привет"}).json()
    assert r["actions"] == [] and "не дала годного ответа" in r["reply"]


def test_an_unavailable_gateway_fails_the_turn_with_the_reason(admin, gate):
    gate.script = [hmai.Unavailable("HMC unreachable: refused")]
    r = admin.post(_u("/api/chat"), json={"message": "привет"}).json()
    assert r["actions"] == [] and "HMC unreachable: refused" in r["reply"]


def test_a_purpose_off_in_hmc_turns_the_turn_off(admin, gate):
    gate.script = [hmai.NoModel("no_model")]
    r = admin.post(_u("/api/chat"), json={"message": "привет"}).json()
    assert r["configured"] is False and "HMC" in r["reply"]


def test_text_ask_none_turns_chat_off_and_tree_stays(admin, gate):
    _hold(ai_ask={"backend": "none"})
    r = admin.post(_u("/api/chat"), json={"message": "привет"}).json()
    assert r["configured"] is False and "HMC" in r["reply"] and gate.calls == []
    assert admin.get(_u("/api/trees")).status_code == 200


def test_photo_reads_first_then_asks_on_text(admin, gate):
    _hold(ai_ask=ASK, ai_extract=EXTRACT)
    gate.script = [PAGE, _say("Понял.")]
    r = admin.post(_u("/api/chat"), json={"message": "", "images": [PNG]}).json()
    vision, ask = gate.calls
    assert vision["purpose"] == "vision.extract" and vision["job"].startswith("photo:")
    assert vision["input"]["images"] == [b"\x89PNG not really"] and vision["input"]["format"] == "json"
    assert vision["input"]["system"] == llm.EXTRACT
    assert ask["purpose"] == "text.ask" and "images" not in ask["input"]
    assert "Иван Петров → Мария Петрова: родитель" in ask["input"]["prompt"]
    assert r["transcript"] == "Люди:\n- Иван Петров, род. 1901\n- Мария Петрова\nСвязи:\n- Иван Петров → Мария Петрова: родитель"


def test_a_reading_with_no_people_is_not_accepted(admin, gate):
    gate.run = lambda purpose, input, job, rung="basic": {
        "output": '{"people": []}', "rung": rung, "model": "m", "usage": {}, "next": None}
    r = admin.post(_u("/api/chat"), json={"message": "", "images": [PNG]}).json()
    assert "no people read" in r["reply"] and r["actions"] == []


def test_extract_not_in_the_agreed_shape_is_shown_as_read():
    assert llm.render_extract("Иван Петров, 1901") == "Иван Петров, 1901"
    assert llm.render_extract('{"people": []}') == '{"people": []}'
    assert "Не прочитано: угол" in llm.render_extract('{"people": [{"id": "a", "name": "X"}], "unreadable": ["угол"]}')


def test_extract_none_refuses_photos_keeps_text_chat(admin, gate):
    _hold(ai_ask=ASK, ai_extract={"backend": "none"})
    r = admin.post(_u("/api/chat"), json={"message": "", "images": [PNG]}).json()
    assert "HMC" in r["reply"] and gate.calls == []
    assert admin.post(_u("/api/chat"), json={"message": "привет"}).json()["reply"] == "Понял."


def test_a_process_without_hmcs_address_fails_the_turn_not_the_app(admin):
    llm._GATE[:] = []
    r = admin.post(_u("/api/chat"), json={"message": "привет"}).json()
    assert r["actions"] == [] and "HMC" in r["reply"]
