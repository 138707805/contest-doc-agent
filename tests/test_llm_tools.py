"""LLM 모드 보조 도구·사용량 추적 단위 테스트(실제 모델 호출 없음)."""
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage

from agents import graph, rules, tools
from agents.trace import TraceHandler
from agents.workspace import CURRENT, EXAMPLE, RunContext, load_json, load_store, reset_runtime


def _ctx(event_id="c1"):
    ev = load_json(EXAMPLE / "events" / f"{event_id}.json")
    reset_runtime()
    ctx = RunContext(event=ev)
    CURRENT.set(ctx)
    return ctx


def _analysis_from_notice(path="notices/A_greendata_2026.txt", nid="HB-2026-031"):
    text = (EXAMPLE / path).read_text(encoding="utf-8")
    parsed = rules.parse_notice(text, path)
    parsed["hash"] = rules.doc_hash(text)
    return {"notice_id": nid, "title": parsed["title"], "kind": parsed["kind"], "is_new": True, "changes": [],
            "unchanged": [], "fields": parsed["fields"], "docs": parsed["docs"]}, parsed["hash"]


def test_write_requirements_from_analysis_saves_and_validates():
    _ctx()
    analysis, h = _analysis_from_notice()
    out = json.loads(tools.write_requirements_from_analysis.invoke(
        {"analysis": analysis, "source_doc": "notices/A_greendata_2026.txt", "source_hash": h}))
    assert out["ok"] is True and out["created"] is True
    store = load_store()
    assert store["contests"]["HB-2026-031"]["fields"]["deadline"]["value"] == "2027-01-15T18:00:00+09:00"
    assert any(p["hash"] == h for p in store["processed"])

    bad = dict(analysis)
    bad["fields"] = {"deadline": {"value": "내일", "evidence": {"doc": "x", "page": 1, "quote": "q"}}}
    out2 = json.loads(tools.write_requirements_from_analysis.invoke(
        {"analysis": bad, "source_doc": "notices/A_greendata_2026.txt", "source_hash": "other"}))
    assert out2["ok"] is False and "deadline" in out2["error"]


def test_build_requirement_checklist_and_format_checklist():
    _ctx()
    analysis, h = _analysis_from_notice()
    tools.write_requirements_from_analysis.invoke({"analysis": analysis, "source_doc": "notices/A_greendata_2026.txt", "source_hash": h})
    out = json.loads(tools.build_requirement_checklist.invoke({"notice_id": "HB-2026-031"}))
    assert out["ok"] is True and "제출 전 체크리스트" in out["markdown"] and out["evidence"]

    items = [{"id": "page_limit", "label": "분량 — 기획서 10쪽 이내", "status": "risk", "detail": "현재 12쪽 → 2쪽 초과",
              "evidence": [{"doc": "drafts/A_draft_v1.txt", "page": 12, "line": 1, "quote": "부록 B. 참고 문헌"}]}]
    fmt = json.loads(tools.format_checklist.invoke({"title": "2026 그린데이터 아이디어 공모전 / A_draft_v1.txt", "items": items}))
    assert fmt["ok"] is True and "⛔" in fmt["markdown"] and fmt["summary"]["risk"] == 1
    bad = json.loads(tools.format_checklist.invoke({"title": "t", "items": [{**items[0], "status": "todo"}]}))
    assert bad["ok"] is False


def test_trace_handler_records_llm_usage_only_for_real_model():
    ctx = _ctx()
    h = TraceHandler(ctx)
    msg = AIMessage(content="", tool_calls=[{"name": "read_document", "args": {"path": "x"}, "id": "t1", "type": "tool_call"}])
    resp = SimpleNamespace(generations=[[SimpleNamespace(message=msg)]],
                           llm_output={"token_usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
                                       "model_name": "@cf/google/gemma-4-26b-a4b-it"})
    h.on_chat_model_start({}, [], run_id="r1")
    h.on_llm_end(resp, run_id="r1")
    assert len(ctx.llm_calls) == 1
    c = ctx.llm_calls[0]
    assert c["model"] == "@cf/google/gemma-4-26b-a4b-it" and c["total_tokens"] == 120 and c["tool_calls"] == ["read_document"]
    # 규칙 정책 모델처럼 llm_output이 비면 기록하지 않는다
    h.on_llm_end(SimpleNamespace(generations=[[SimpleNamespace(message=msg)]], llm_output=None), run_id="r2")
    assert len(ctx.llm_calls) == 1


def test_analysis_validation_rejects_empty_forbidden_and_empty_changes_on_correction():
    _ctx()
    analysis, h = _analysis_from_notice()
    analysis["fields"]["privacy"] = {"value": {"forbidden": [], "filename_too": False},
                                      "evidence": {"doc": "notices/A_greendata_2026.txt", "page": 2, "line": 2, "quote": "- 참가 신청서(양식 1) [필수]"}}
    out = json.loads(tools.write_requirements_from_analysis.invoke(
        {"analysis": analysis, "source_doc": "notices/A_greendata_2026.txt", "source_hash": h}))
    assert out["ok"] is False and "privacy" in out["error"]

    # 시드에 이미 있는 NURI-2026-005를 정정하는데 마감만 바꾸고 changes를 비우면 거부된다.
    _ctx("c2")
    text = (EXAMPLE / "notices/B_nuri_correction_1.txt").read_text(encoding="utf-8")
    parsed = rules.parse_notice(text, "notices/B_nuri_correction_1.txt")
    prev = load_store()["contests"]["NURI-2026-005"]
    fields = {k: dict(v) for k, v in prev["fields"].items()}
    fields["deadline"] = {"value": "2027-01-04T23:59:00+09:00",
                          "evidence": {"doc": "notices/B_nuri_correction_1.txt", "page": 1, "line": 9, "quote": parsed["title"]}}
    analysis = {"notice_id": "NURI-2026-005", "title": parsed["title"], "kind": "correction", "is_new": False, "changes": [],
                "unchanged": [], "fields": fields, "docs": prev["docs"]}
    out = json.loads(tools.write_requirements_from_analysis.invoke(
        {"analysis": analysis, "source_doc": "notices/B_nuri_correction_1.txt", "source_hash": "h2"}))
    assert out["ok"] is False and "changes" in out["error"] and "deadline" in out["error"]

    analysis["changes"] = [{"field": "deadline", "label": "접수 마감 연장", "old": prev["fields"]["deadline"]["value"],
                            "new": "2027-01-04T23:59:00+09:00", "old_evidence": None,
                            "evidence": {"doc": "notices/B_nuri_correction_1.txt", "page": 1, "line": 9, "quote": parsed["title"]}}]
    out = json.loads(tools.write_requirements_from_analysis.invoke(
        {"analysis": analysis, "source_doc": "notices/B_nuri_correction_1.txt", "source_hash": "h2"}))
    assert out["ok"] is True and out["n_changes"] == 1 and out["created"] is False


def test_model_info_switches_to_llm_with_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/api/v1")
    monkeypatch.setenv("OPENAI_MODEL", "@cf/google/gemma-4-26b-a4b-it")
    info = graph.model_info()
    assert info["engine"] == "llm" and info["llm_called"] is True and info["model"] == "@cf/google/gemma-4-26b-a4b-it"
    assert graph.model_info(force_policy=True)["llm_called"] is False
