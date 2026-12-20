"""제출된 실행 기록(records/c1~c8.json)이 실제 LLM 모드로 만들어졌는지 검증한다(네트워크 호출 없음)."""
from agents import run
from agents.workspace import RECORDS, load_json


def test_submitted_records_are_real_llm_runs():
    for cid in run.CASES:
        rec = load_json(RECORDS / f"{cid}.json")
        ev = rec["input"]["event"]
        assert rec["mode"]["engine"] == "llm" and rec["mode"]["llm_called"] is True, cid
        assert "gemini" in rec["mode"]["model"], cid
        usage = rec["llm_usage"]
        assert usage["called"] is True and usage["calls"] > 0 and usage["total_tokens"] > 0 and usage["models"], cid
        # 대회 기준 시나리오: 행동/침묵/거절/보류/승인 실행이 기대 결과와 일치한다
        assert rec["final"]["decision"] == ev["expected"]["outcome"], cid
        # LLM 호출별 추적(모델명·토큰)이 단계 기록과 함께 남아 있다
        assert any(s["type"] == "model" for s in rec["deep_agents"]["steps"]), cid


def test_approval_gate_holds_in_llm_records():
    assert load_json(RECORDS / "c6.json")["executed_external_actions"] == []
    assert load_json(RECORDS / "c7.json")["executed_external_actions"] == []
    assert len(load_json(RECORDS / "c8.json")["executed_external_actions"]) == 1
