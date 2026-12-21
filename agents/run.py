"""로컬 이벤트 재생 실행기.

    python -m agents.run --case c2            # c1까지 상태를 재생한 뒤 c2 처리, records/c2.json 기록
    python -m agents.run --all                # c1~c8 전부 처리 + web/public/replay 로 내보내기
    python -m agents.run --case c6 --decision approve   # 승인 카드 결정을 바꿔서 실행
    python -m agents.run --rebuild-seed       # example/state/store_seed.json 재생성(이전 상태)

API 키가 없으면 규칙 정책 모델로 그래프를 실행하고, 기록에 그 사실을 명시한다.
"""
from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import shutil
import sys
from datetime import datetime

from langgraph.types import Command

from . import rules
from .graph import build_agent, model_info
from .trace import TraceHandler, langsmith_status
from .workspace import (CURRENT, EXAMPLE, RECORDS, ROOT, RUNTIME, SEED, RunContext, build_seed, dump_json, load_json,
                        load_store, reset_runtime)

CASES = [f"c{i}" for i in range(1, 9)]
WEB_REPLAY = ROOT / "web" / "public" / "replay"
DECISION_KO = {"approve": "승인", "hold": "보류", "reject": "거절"}


def load_event(case_id: str) -> dict:
    return load_json(EXAMPLE / "events" / f"{case_id}.json")


def _store_view(now: str) -> dict:
    store = load_store()
    prof, cal = load_json(EXAMPLE / "profile.json"), load_json(EXAMPLE / "calendar.json")
    return {"status": store["status"], "processed": len(store["processed"]),
            "schedule": rules.build_schedule(store, datetime.fromisoformat(now), prof, cal)}


def run_case(case_id: str, decision: dict | None = None, force_policy: bool = False) -> dict:
    ev = load_event(case_id)
    info = model_info(force_policy)
    ls = langsmith_status()
    ctx = RunContext(event=ev)
    token = CURRENT.set(ctx)
    started = datetime.now(rules.KST).isoformat(timespec="seconds")
    before = _store_view(ev["received_at"])
    try:
        agent = build_agent(info, ev["received_at"])
        cfg = {"configurable": {"thread_id": f"{case_id}"}, "callbacks": [TraceHandler(ctx)], "recursion_limit": 300,
               "run_name": f"deadline-keeper-{case_id}", "tags": ["contest-doc-agent", case_id], "metadata": {"case": case_id}}
        msg = f"새 이벤트가 도착했습니다. 절차에 따라 처리하세요.\n```json\n{json.dumps(ev, ensure_ascii=False)}\n```"
        out = agent.invoke({"messages": [{"role": "user", "content": msg}]}, cfg)
        if out.get("__interrupt__"):
            req = out["__interrupt__"][0].value
            action = req["action_requests"][0]
            ctx.approval = {"tool": action["name"], "args": action["args"], "description": action.get("description", ""),
                            "allowed": req["review_configs"][0]["allowed_decisions"] + ["hold"], "status": "pending"}
            ctx.step("approval_request", action["name"], f"승인 카드 표시: {action['args'].get('destination')} — {action['args'].get('summary')}")
            d = decision or ev.get("simulated_human_decision") or {"decision": "hold", "reason": "결정 없음 — 기본값 보류"}
            ctx.approval.update({"decision": d["decision"], "reason": d["reason"], "decided_by": "human (이벤트 파일에 기록된 데모 결정)"})
            ctx.step("approval_decision", d["decision"], f"[{DECISION_KO[d['decision']]}] 사유: {d['reason']}")
            if d["decision"] == "approve":
                out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
                ctx.approval["status"] = "approved"
            elif d["decision"] == "reject":
                out = agent.invoke(Command(resume={"decisions": [{"type": "reject", "message": d["reason"]}]}), cfg)
                ctx.approval["status"] = "rejected"
            else:  # 보류: 그래프를 재개하지 않는다 → 외부 전송 도구는 실행되지 않은 채 대기
                ctx.approval["status"] = "held"
                ctx.notes.append({"decision": "hold", "reason": f"사용자가 [보류] → send_submission 미실행, 그래프는 승인 대기 상태로 유지. 사유: {d['reason']}"})
                ctx.step("final", "보류", ctx.notes[-1]["reason"])
        final_msg = out["messages"][-1].content if not ctx.approval or ctx.approval["status"] != "held" else ctx.notes[-1]["reason"]
        todos = out.get("todos", [])
    finally:
        CURRENT.reset(token)
    after = _store_view(ev["received_at"])
    last = ctx.notes[-1] if ctx.notes else {"decision": "unknown", "reason": ""}
    llm_calls = ctx.llm_calls
    llm_usage = {"called": bool(info.get("llm_called")), "calls": len(llm_calls),
                 "models": sorted({c["model"] for c in llm_calls if c.get("model")}),
                 "prompt_tokens": sum(c.get("prompt_tokens", 0) for c in llm_calls),
                 "completion_tokens": sum(c.get("completion_tokens", 0) for c in llm_calls),
                 "total_tokens": sum(c.get("total_tokens", 0) for c in llm_calls),
                 "latency_ms": sum(c.get("ms") or 0 for c in llm_calls)}
    record = {
        "case_id": case_id, "title": ev["title"],
        "mode": {**info, "framework": f"deepagents {md.version('deepagents')} / langchain {md.version('langchain')} / langgraph {md.version('langgraph')}",
                 "label": "Deep Agents 그래프 실행 + 규칙 엔진 정책(모델 호출 없음)" if info["engine"] == "rule-policy" else f"Deep Agents + 실제 LLM({info['model']}) 판단"},
        "langsmith": ls,
        "llm_usage": llm_usage,
        "run": {"started_at": started, "duration_ms": ctx.steps[-1]["t_ms"] if ctx.steps else 0},
        "input": {"event": ev, "attachment_head": (EXAMPLE / ev["attachment"]).read_text(encoding="utf-8").splitlines()[:6]},
        "deep_agents": {"todos": todos, "subagents_used": sorted({s["name"] for s in ctx.steps if s["type"] == "subagent_start"}),
                        "steps": ctx.steps},
        "docs_read": ctx.docs_read,
        "evidence": ctx.evidence,
        "tool_calls": ctx.tool_calls,
        "state_writes": ctx.state_writes,
        "outputs": ctx.deliverables,
        "approval": ctx.approval,
        "executed_external_actions": ctx.executed,
        "final": {"decision": last["decision"], "reason": last["reason"], "message": final_msg},
        "state_before": before, "state_after": after,
    }
    return record


def write_record(rec: dict) -> None:
    dump_json(RECORDS / f"{rec['case_id']}.json", rec)


def export_web(records: list[dict]) -> None:
    WEB_REPLAY.mkdir(parents=True, exist_ok=True)
    for r in records:
        shutil.copy(RECORDS / f"{r['case_id']}.json", WEB_REPLAY / f"{r['case_id']}.json")
    docs = sorted({p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.glob("*/*.txt")})
    for d in docs:
        (WEB_REPLAY / "docs" / d).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(EXAMPLE / d, WEB_REPLAY / "docs" / d)
    reset_runtime()
    index = {"generated_from": "python -m agents.run --all", "mode": records[0]["mode"],
             "profile": load_json(EXAMPLE / "profile.json"), "calendar": load_json(EXAMPLE / "calendar.json"),
             "initial": _store_view(load_event("c1")["received_at"]), "docs": docs,
             "cases": [{"id": r["case_id"], "title": r["title"], "type": r["input"]["event"]["type"],
                        "received_at": r["input"]["event"]["received_at"], "decision": r["final"]["decision"],
                        "reason": r["final"]["reason"]} for r in records]}
    dump_json(WEB_REPLAY / "index.json", index)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="데드라인 키퍼 — 로컬 이벤트 재생 실행기")
    ap.add_argument("--case", choices=CASES)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--decision", choices=["approve", "hold", "reject"])
    ap.add_argument("--reason", default="CLI에서 지정한 결정")
    ap.add_argument("--policy", action="store_true", help="API 키가 있어도 규칙 정책 모델로 실행")
    ap.add_argument("--rebuild-seed", action="store_true")
    a = ap.parse_args(argv)
    if a.rebuild_seed:
        dump_json(SEED, build_seed())
        print(f"seed → {SEED.relative_to(ROOT)}")
        return 0
    if not (a.case or a.all):
        ap.error("--case 또는 --all 이 필요합니다")
    reset_runtime()
    targets = CASES if a.all else CASES[: CASES.index(a.case) + 1]
    records = []
    for cid in targets:
        is_target = a.all or cid == a.case
        dec = {"decision": a.decision, "reason": a.reason} if a.decision and cid == a.case else None
        rec = run_case(cid, dec, a.policy)
        if is_target:
            write_record(rec)
            records.append(rec)
            print(f"[{cid}] {rec['final']['decision']:<18} {rec['final']['reason'][:110]}")
            print(f"      도구 호출 {len(rec['tool_calls'])} · 단계 {len(rec['deep_agents']['steps'])} · 서브에이전트 {rec['deep_agents']['subagents_used']} · 모드 {rec['mode']['engine']}")
    if a.all:
        export_web(records)
        print(f"web replay → {WEB_REPLAY.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
