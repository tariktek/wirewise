"""Reviewers and approval 2 (Phase 12) with fake chat models: no network, no API key."""

import json
import time

from langchain_core.messages import ToolMessage

from app import pipeline, prompts
from app.catalog import get_catalog
from app.models import Bom, Constraints
from tests.test_graph import BAD_BOM, GOOD_BOM, bom_args, call, no_call, tool, tool_wiring

CAT = get_catalog()


def review(verdict="approve", *issues, coverage=()):
    return {"verdict": verdict, "summary": "Looks fine." if verdict == "approve" else "Needs work.",
            "issues": [{"severity": sev, "message": msg, "instance_ids": []} for sev, msg in issues],
            "coverage": list(coverage)}


APPROVE = review()
REVISE = review("revise", ("major", "Add a battery: the spec says handheld."), ("minor", "Consider an LED."))


def run(bom_chat, review_chat, wiring_chat=None, rounds=2):
    gen = pipeline.Generator(bom_llm=bom_chat, wiring_llm=wiring_chat, review_llm=review_chat, max_review_rounds=rounds)
    return pipeline.recommend("Handheld weather logger", Constraints(), generator=gen, catalog=CAT)


# --- BOM reviewer -------------------------------------------------------------------------------

def test_revise_sends_the_bom_back_with_the_reviewers_notes():
    second = bom_args("bme280", "led_5mm")
    bom_chat = tool(call(GOOD_BOM), call(second))
    review_chat = tool(call(REVISE, "submit_review"), call(APPROVE, "submit_review"))
    resp = run(bom_chat, review_chat)
    assert [c.id for c in resp.bom.components][-1] == "led_5mm"
    r = resp.reviews["bom"]
    assert r.verdict == "approve" and r.rounds == 1 and resp.reviews["wiring"].skipped == "allocator"
    feedback = bom_chat.chat.seen[1][-1]
    assert isinstance(feedback, ToolMessage) and "reviewer" in feedback.content
    assert feedback.content.index("MAJOR") < feedback.content.index("MINOR")
    meta = resp.meta.steps
    assert meta["bom"].initial_error_codes == [] and meta["bom_review"].input_tokens == 200


def test_minor_issues_or_revise_without_major_do_not_send_back():
    for answer in (review("approve", ("minor", "Nit")), review("revise", ("minor", "Only a nit"))):
        bom_chat = tool(call(GOOD_BOM))
        resp = run(bom_chat, tool(call(answer, "submit_review")))
        assert len(bom_chat.chat.seen) == 1 and resp.reviews["bom"].rounds == 0


def test_review_rounds_are_capped():
    bom_chat = tool(call(GOOD_BOM), call(GOOD_BOM))
    review_chat = tool(call(REVISE, "submit_review"), call(REVISE, "submit_review"))
    resp = run(bom_chat, review_chat, rounds=1)
    r = resp.reviews["bom"]
    assert len(bom_chat.chat.seen) == 2 and r.verdict == "revise" and r.rounds == 1
    assert r.wants_changes  # still shown to the user


def test_failed_checks_skip_the_reviewer():
    review_chat = tool()
    resp = run(tool(call(BAD_BOM), call(BAD_BOM), call(BAD_BOM)), review_chat)
    assert resp.reviews["bom"].skipped == "checks_failed" and review_chat.chat.seen == []


def test_unusable_review_does_not_stop_the_plan():
    resp = run(tool(call(GOOD_BOM)), tool(no_call()))
    assert resp.reviews["bom"].skipped == "unusable" and resp.wiring.connections


def test_initial_codes_keep_the_first_answer_after_a_review_round():
    bom_chat = tool(call(GOOD_BOM), call(BAD_BOM), call(GOOD_BOM))
    review_chat = tool(call(REVISE, "submit_review"), call(APPROVE, "submit_review"))
    resp = run(bom_chat, review_chat)
    assert resp.meta.steps["bom"].initial_error_codes == [] and resp.meta.steps["bom"].repair_rounds == 1


def test_bom_review_prompt_and_coverage():
    cov = [{"feature": "Battery", "status": "missing", "instance_ids": []}]
    review_chat = tool(call(review("approve", coverage=cov), "submit_review"))
    resp = run(tool(call(GOOD_BOM)), review_chat)
    assert resp.reviews["bom"].coverage[0].status == "missing"
    system, user = review_chat.chat.seen[0]
    assert "bme280 (" in str(system.content) and "{catalog}" not in str(system.content)
    assert "<bom>" in user.content and "<project_description>" in user.content


def test_offline_plans_are_not_reviewed():
    resp = pipeline.recommend("Weather station with a BME280", Constraints(), generator=pipeline.Generator(), catalog=CAT)
    assert {k: r.skipped for k, r in resp.reviews.items()} == {"bom": "offline", "wiring": "offline"}


# --- Wiring reviewer ----------------------------------------------------------------------------

def test_wiring_reviewer_sends_the_wiring_back():
    good = tool_wiring(Bom.model_validate(GOOD_BOM))
    wiring_chat = tool(call(good, "submit_wiring"), call(good, "submit_wiring"))
    wiring_review = review("revise", ("major", "Add a safety warning about the USB supply."))
    review_chat = tool(call(APPROVE, "submit_review"), call(wiring_review, "submit_review"),
                       call(dict(APPROVE, coverage=[{"feature": "x", "status": "covered", "instance_ids": []}]),
                            "submit_review"))
    resp = run(tool(call(GOOD_BOM)), review_chat, wiring_chat=wiring_chat)
    assert len(wiring_chat.chat.seen) == 2 and resp.reviews["wiring"].rounds == 1
    assert resp.reviews["wiring"].coverage == []  # coverage belongs to the BOM review
    user = review_chat.chat.seen[1][1].content
    assert "<wiring>" in user and "GPIO21" in user


# --- Approval 2 ---------------------------------------------------------------------------------

def test_bom_approval_pauses_with_a_partial_plan_and_wires_the_edited_bom():
    events = list(pipeline.plan_events("Weather station with a BME280 and an OLED display", Constraints(), ["bom"],
                                       generator=pipeline.Generator(), catalog=CAT))
    pause = events[-1]
    assert pause["type"] == "interrupt" and pause["stage"] == "bom"
    nodes = [e["node"] for e in events[:-1]]
    assert nodes[-1] == "bom_reviewer" and "wiring_designer" not in nodes
    data = pause["data"]
    assert data["wiring"]["connections"] == [] and set(data["validation"]) == {"bom"} and "wiring" not in data["meta"]["steps"]
    bom = Bom.model_validate(data["bom"])
    bom.components = [c for c in bom.components if c.id != "ssd1306_oled"]
    events = list(pipeline.resume_events(pause["thread_id"], bom=bom, catalog=CAT, generator=pipeline.Generator()))
    assert events[0]["node"] == "bom_approval" and events[0]["edited"] is True
    result = events[-1]["data"]
    assert "ssd1306_oled" not in [c["id"] for c in result["bom"]["components"]] and result["wiring"]["connections"]
    assert not any("oled" in json.dumps(c) for c in result["wiring"]["connections"])


def test_bom_approval_waits_for_a_slow_checkpoint_save(monkeypatch):
    put = pipeline.THREADS.saver.put

    def slow_put(*args, **kwargs):
        time.sleep(0.02)
        return put(*args, **kwargs)

    monkeypatch.setattr(pipeline.THREADS.saver, "put", slow_put)
    pause = list(pipeline.plan_events("Weather station with a BME280", Constraints(), ["bom"],
                                      generator=pipeline.Generator(), catalog=CAT))[-1]
    assert pause["stage"] == "bom" and pause["data"]["bom"]["components"]


def test_both_approvals_in_one_plan():
    gen = pipeline.Generator()
    pause = list(pipeline.plan_events("Weather station with a BME280", Constraints(), ["spec", "bom"],
                                      generator=gen, catalog=CAT))[-1]
    assert pause["stage"] == "spec"
    pause = list(pipeline.resume_events(pause["thread_id"], None, generator=gen, catalog=CAT))[-1]
    assert pause["stage"] == "bom"
    last = list(pipeline.resume_events(pause["thread_id"], None, generator=gen, catalog=CAT))
    assert last[0]["edited"] is False and last[-1]["type"] == "result"


def test_review_message_format():
    from app.models import ReviewIssue
    msg = prompts.review_message([ReviewIssue(severity="minor", message="m", instance_ids=["led1"]),
                                  ReviewIssue(severity="major", message="M")], "submit_bom")
    assert msg.splitlines()[1] == "- MAJOR: M" and msg.splitlines()[2] == "- MINOR [led1]: m"
