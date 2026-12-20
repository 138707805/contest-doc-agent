"""Deep Agents 그래프를 규칙 정책 모델로 끝까지 실행해 8개 사례의 결과를 검증한다."""
import pytest

from agents import run
from agents.workspace import RUNTIME, reset_runtime


@pytest.fixture(scope="module")
def records():
    reset_runtime()
    return {cid: run.run_case(cid, force_policy=True) for cid in run.CASES}


def test_expected_outcomes(records):
    for cid, rec in records.items():
        assert rec["final"]["decision"] == rec["input"]["event"]["expected"]["outcome"], cid
        assert rec["mode"]["llm_called"] is False and rec["mode"]["engine"] == "rule-policy"


def test_deep_agents_steps_present(records):
    r = records["c2"]
    types = {s["type"] for s in r["deep_agents"]["steps"]}
    assert {"plan", "model", "tool", "subagent_start", "subagent_end", "final"} <= types
    assert r["deep_agents"]["subagents_used"] == ["notice-analyst", "reply-writer"]
    assert "notices/B_nuri_correction_1.txt" in r["docs_read"]
    assert r["evidence"] and all({"doc", "page", "quote"} <= e.keys() for e in r["evidence"])
    assert "reply_draft" in r["outputs"] and "schedule" in r["outputs"]


def test_silence_changes_nothing(records):
    for cid in ("c3", "c4"):
        r = records[cid]
        assert not r["state_writes"] and not r["outputs"], cid
        assert r["state_before"]["schedule"] == r["state_after"]["schedule"]
    assert records["c3"]["deep_agents"]["subagents_used"] == []  # 중복은 해시 대조만으로 종료


def test_external_action_only_after_approval(records):
    assert records["c6"]["executed_external_actions"] == [] and records["c6"]["approval"]["status"] == "rejected"
    assert records["c7"]["executed_external_actions"] == [] and records["c7"]["approval"]["status"] == "held"
    assert "권고: 보류" in records["c7"]["approval"]["args"]["summary"]
    assert len(records["c8"]["executed_external_actions"]) == 1 and records["c8"]["approval"]["status"] == "approved"
    assert sorted(p.name for p in (RUNTIME / "outbox").iterdir()) == ["c8_HB-2026-031.json"]


def test_rejection_reason_recorded(records):
    assert "2분 30초" in records["c6"]["final"]["reason"]
    assert "블라인드" in records["c7"]["final"]["reason"]
