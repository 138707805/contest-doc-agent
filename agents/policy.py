"""규칙 정책 모델(RulePolicyModel): LLM 자리에 꽂는 결정적 채팅 모델.

API 키가 없는 환경에서도 Deep Agents 그래프(계획 write_todos → 서브에이전트 task →
커스텀 도구 → 승인 인터럽트)를 '실제로' 실행하기 위한 장치다. 모델 호출은 없다.
각 에이전트의 판단 절차는 아래 *_plan 제너레이터에 순서대로 적혀 있고, 판단 자체는
rules.py(결정적 규칙 엔진)가 한다. 매 턴마다 지금까지의 도구 결과를 제너레이터에
다시 흘려 넣어 "다음 행동"을 얻는다(상태 없는 재생 방식이라 체크포인트 재개에도 안전).
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Generator

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from . import rules

Action = tuple  # ("call", name, args, thought)


def call(name: str, args: dict, thought: str) -> Action:
    return ("call", name, args, thought)


def payload_of(text: str) -> dict:
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    return json.loads(m.group(1)) if m else {}


def j(result: Any) -> Any:
    try:
        return json.loads(result)
    except (TypeError, ValueError):
        return result


def doc_text(doc: dict) -> str:
    """read_document 결과(쪽 목록)를 쪽 구분자가 있는 원문으로 되돌린다."""
    return "\n".join(f"=== {p['page']}쪽 ===\n{p['text']}" for p in doc["pages"])


def todos(items: list[str], done: int) -> dict:
    return {"todos": [{"content": t, "status": "completed" if i < done else "in_progress" if i == done else "pending"}
                      for i, t in enumerate(items)]}


def task(subagent: str, instruction: str, data: dict) -> dict:
    return {"subagent_type": subagent,
            "description": f"{instruction}\n```json\n{json.dumps(data, ensure_ascii=False)}\n```"}


# ---------------- 오케스트레이터 ----------------
NOTICE_TODOS = ["원문 읽기", "처리 이력과 대조(중복 판별)", "공고 분석가: 요구사항 추출·이전 상태 비교",
                "실제 변경만 저장소·일정표에 반영", "체크리스트·문의 초안 작성", "판단 기록"]
DRAFT_TODOS = ["초안 검수자: 요구사항 대조 점검", "체크리스트·조치안 작성", "일정표 상태 갱신", "판단 기록"]
SUBMIT_TODOS = ["초안 검수자: 제출 직전 재점검", "체크리스트 저장", "승인 카드로 제출 요청(승인 전 실행 금지)", "결과 기록"]


def orchestrator_plan(p: dict) -> Generator[Action, Any, str]:
    ev = p
    if ev["type"] == "notice_file":
        return (yield from _notice_flow(ev))
    if ev["type"] == "draft_file":
        return (yield from _draft_flow(ev))
    if ev["type"] == "submit_request":
        return (yield from _submit_flow(ev))
    yield call("write_log", {"decision": "silent", "reason": f"처리 규칙이 없는 이벤트 유형: {ev['type']}", "evidence": []}, "알 수 없는 이벤트")
    return "알 수 없는 이벤트 유형이라 아무 것도 하지 않았습니다."


def _notice_flow(ev: dict):
    T = NOTICE_TODOS
    yield call("write_todos", todos(T, 0), f"공고 파일 이벤트({ev['subject']}). 새 공고·정정·중복 여부를 원문으로 판별하는 계획을 세운다.")
    doc = j((yield call("read_document", {"path": ev["attachment"]}, "판단 전에 원문부터 읽는다.")))
    first = {"doc": ev["attachment"], "page": 1, "line": 1, "quote": doc["pages"][0]["text"].strip().splitlines()[0]}
    yield call("write_todos", todos(T, 1), f"원문 {doc['n_pages']}쪽 확인. 정규화 해시 {doc['hash']}.")
    st = j((yield call("read_requirements", {}, "이미 처리한 공지인지 처리 이력의 해시와 대조한다.")))
    dup = next((x for x in st["processed"] if x["hash"] == doc["hash"]), None)
    if dup:
        reason = (f"중복 공지: 본문 해시 {doc['hash']}가 {dup['at'][:16].replace('T', ' ')}에 처리한 「{dup['doc']}」와 같습니다"
                  f"(공백·줄바꿈만 다름). 새로 반영할 내용이 없어 알림·수정 없이 침묵합니다.")
        yield call("write_todos", {"todos": [{"content": t, "status": "completed" if i < 2 else "pending"} for i, t in enumerate(T)]},
                   "중복으로 판정. 이후 단계는 실행하지 않는다.")
        yield call("write_log", {"decision": "silent", "reason": reason, "evidence": [first]}, "침묵 사유를 기록한다.")
        return "침묵 — " + reason
    yield call("write_todos", todos(T, 2), "처리 이력에 없는 본문. 공고 분석가에게 요구사항 추출과 이전 상태 비교를 맡긴다.")
    a = j((yield call("task", task("notice-analyst", "공고 원문을 읽고 요구사항(마감·서류·분량·용량·파일명·블라인드·형식·제출처)을 근거와 함께 추출한 뒤, 저장소의 이전 상태와 비교해 실제로 바뀐 항목만 골라라.",
                                    {"path": ev["attachment"]}), "공고 분석가 호출")))
    nid = a["notice_id"]
    if not a["is_new"] and not a["changes"]:
        same = ", ".join(f"{u['label']} {rules.fmt_field(u['field'], u['value'])}" for u in a["unchanged"])
        reason = f"변경 없음: {a['kind_ko']} 문서지만 저장된 요구사항과 비교한 결과 바뀐 항목이 없습니다({same}). 알림·수정 없이 침묵합니다."
        yield call("write_todos", {"todos": [{"content": t, "status": "completed" if i < 3 else "pending"} for i, t in enumerate(T)]},
                   "실제 변경 0건. 반영 단계는 건너뛴다.")
        yield call("write_log", {"decision": "silent", "reason": reason, "evidence": [u["evidence"] for u in a["unchanged"]][:4]}, "침묵 사유 기록")
        return "침묵 — " + reason
    yield call("write_todos", todos(T, 3), f"{'새 공모전 등록' if a['is_new'] else f'실제 변경 {len(a['changes'])}건 반영, 재안내 {len(a['unchanged'])}건은 유지'}.")
    yield call("write_requirements", {"notice_id": nid, "requirements": a["requirements_after"], "applied_changes": a["changes"],
                                      "source_doc": ev["attachment"], "source_hash": doc["hash"]}, "요구사항 저장소 갱신")
    status = "신규 등록" if a["is_new"] else "정정 반영: " + "·".join(dict.fromkeys(c["label"] for c in a["changes"]))
    hl = {nid: [{"label": "신규 공모전", "old": None, "new": rules.fmt_value(a["requirements_after"]["fields"]["deadline"]["value"])}]} if a["is_new"] \
        else {nid: [{"label": c["label"], "old": c["old"], "new": c["new"]} for c in a["changes"]]}
    yield call("write_schedule", {"highlight_changes": hl, "status_updates": {nid: status}}, "일정표에 변경점을 표시한다.")
    yield call("write_todos", todos(T, 4), "결과물 작성 단계.")
    prof = j((yield call("read_profile", {}, "개인 선호(목표일 버퍼·블라인드 엄격 점검)와 캘린더 충돌을 반영한다.")))
    now = datetime.fromisoformat(ev["received_at"])
    items = rules.requirement_checklist(a["requirements_after"], now, prof["profile"], prof["calendar"])
    title = rules.short_title(a["requirements_after"]["title"])
    md = rules.render_checklist(title + (" (정정 반영)" if not a["is_new"] else ""), items)
    if a["changes"]:
        md += "\n\n### 이번에 바뀐 것\n" + "\n".join(
            f"- **{c['label']}**: {rules.fmt_value(c['old'])} → {rules.fmt_value(c['new'])} (근거: {c['evidence']['doc']} {c['evidence']['page']}쪽 「{c['evidence']['quote']}」)"
            for c in a["changes"])
        if a["unchanged"]:
            md += "\n\n### 재안내(변경 없음, 반영 안 함)\n" + "\n".join(f"- {u['label']}: {rules.fmt_field(u['field'], u['value'])}" for u in a["unchanged"])
    yield call("write_deliverable", {"kind": "checklist", "title": f"제출 전 체크리스트 — {title}", "markdown": md,
                                     "evidence": [e for i in items for e in i["evidence"]]}, "체크리스트 저장")
    replied = False
    if a["changes"]:
        r = j((yield call("task", task("reply-writer", "정정 사항 중 참가자가 주최 측에 확인해야 할 것이 있으면 근거를 붙인 짧은 문의 초안을 써라. 없으면 null.",
                                        {"notice_id": nid, "changes": a["changes"]}), "회신 초안 작성자 호출")))
        if r.get("reply"):
            replied = True
            yield call("write_deliverable", {"kind": "reply_draft", "title": r["reply"]["subject"], "markdown": r["markdown"],
                                             "evidence": r["reply"]["evidence"]}, "문의 초안 저장(발송은 하지 않음)")
    yield call("write_todos", todos(T, 5), "기록 단계.")
    reason = (f"새 공모전 「{title}」 등록: 요구사항 {len(a['requirements_after']['fields'])}개 항목과 서류 {len(a['requirements_after']['docs'])}종을 근거와 함께 저장, 일정표·체크리스트 생성."
              if a["is_new"] else
              f"「{title}」 정정 공지에서 실제 변경 {len(a['changes'])}건(" + ", ".join(c["label"] for c in a["changes"]) +
              f")만 반영, 재안내 {len(a['unchanged'])}건은 유지." + (" 신청서 양식 관련 문의 초안 작성." if replied else ""))
    yield call("write_log", {"decision": "acted", "reason": reason, "evidence": [c["evidence"] for c in a["changes"]][:4] or [first]}, "판단 기록")
    yield call("write_todos", todos(T, len(T)), "모든 단계 완료.")
    return "처리 완료 — " + reason


def _review(ev: dict, instruction: str):
    r = j((yield call("task", task("draft-reviewer", instruction, {"draft_path": ev["attachment"], "notice_id": ev.get("contest_id", "")}),
                      "초안 검수자 호출")))
    return r


def _draft_flow(ev: dict):
    T = DRAFT_TODOS
    yield call("write_todos", todos(T, 0), "초안 파일 도착. 해당 공모전 요구사항과 대조 점검을 계획한다.")
    r = yield from _review(ev, "초안을 원문 그대로 읽고, 저장소의 요구사항(필수 서류·분량·용량·파일명·블라인드·형식·제출처·양식)과 대조해 통과/주의/위험 체크리스트와 조치안을 만들어라.")
    s = r["summary"]
    yield call("write_todos", todos(T, 1), f"판정 {rules.STATUS_KO[s['verdict']]}: 위험 {s['risk']} · 주의 {s['warn']} · 통과 {s['pass']}.")
    yield call("write_deliverable", {"kind": "checklist", "title": r["title"], "markdown": r["checklist_md"],
                                     "evidence": [e for i in r["items"] for e in i["evidence"]]}, "체크리스트 저장")
    if r["actions"]:
        yield call("write_deliverable", {"kind": "action_plan", "title": "조치안", "markdown": "## 조치안(우선순위 순)\n" +
                                         "\n".join(f"{n}. {a}" for n, a in enumerate(r["actions"], 1)), "evidence": []}, "조치안 저장")
    yield call("write_todos", todos(T, 2), "일정표 상태 배지 갱신.")
    yield call("write_schedule", {"highlight_changes": {}, "status_updates": {r["notice_id"]: f"초안 점검: 위험 {s['risk']} · 주의 {s['warn']}"}}, "상태 갱신")
    reason = f"초안 점검 결과 위험 {s['risk']}건 · 주의 {s['warn']}건. 위험 항목: " + ", ".join(i["label"] for i in r["items"] if i["status"] == "risk") \
        if s["risk"] else f"초안 점검 결과 위험 없음(주의 {s['warn']}건)."
    yield call("write_todos", todos(T, 3), "기록")
    yield call("write_log", {"decision": "acted", "reason": reason, "evidence": [e for i in r["items"] if i["status"] == "risk" for e in i["evidence"][:2]][:6]}, "판단 기록")
    yield call("write_todos", todos(T, len(T)), "완료")
    return "처리 완료 — " + reason


def _submit_flow(ev: dict):
    T = SUBMIT_TODOS
    yield call("write_todos", todos(T, 0), "제출 요청. 외부 전송이므로 재점검 후 승인 카드로만 진행한다.")
    r = yield from _review(ev, "제출 직전 재점검: 초안을 원문 그대로 읽고 요구사항과 대조해 통과/주의/위험 체크리스트를 만들어라.")
    s = r["summary"]
    yield call("write_todos", todos(T, 1), f"재점검 판정 {rules.STATUS_KO[s['verdict']]}.")
    yield call("write_deliverable", {"kind": "checklist", "title": r["title"], "markdown": r["checklist_md"],
                                     "evidence": [e for i in r["items"] for e in i["evidence"]]}, "체크리스트 저장")
    st = j((yield call("read_requirements", {"notice_id": r["notice_id"]}, "제출처(채널·주소)를 저장소에서 확인한다.")))
    dest = st["requirements"]["fields"]["destination"]["value"]
    rec = "권고: 보류 — 위험 항목 " + ", ".join(i["label"] for i in r["items"] if i["status"] == "risk") if s["risk"] \
        else "권고: 제출 가능" + (f"(주의 {s['warn']}건 확인)" if s["warn"] else "")
    yield call("write_todos", todos(T, 2), rec)
    res = yield call("send_submission", {"notice_id": r["notice_id"], "channel": dest["channel"], "destination": dest["address"],
                                         "files": [r["filename"]], "summary": f"판정 {rules.STATUS_KO[s['verdict']]} (위험 {s['risk']} · 주의 {s['warn']} · 통과 {s['pass']}). {rec}"},
                     f"외부 전송 도구 호출 → 승인 카드 표시. {rec}")
    out = j(res)
    yield call("write_todos", todos(T, 3), "승인 결과 기록")
    if isinstance(out, dict) and out.get("sent"):
        yield call("write_schedule", {"highlight_changes": {}, "status_updates": {r["notice_id"]: "제출 완료(승인됨)"}}, "상태: 제출 완료")
        reason = f"사용자가 [승인] → {dest['address']}로 제출 실행(데모: outbox 기록)."
        yield call("write_log", {"decision": "approved_executed", "reason": reason, "evidence": [st["requirements"]["fields"]["destination"]["evidence"]]}, "실행 기록")
    else:
        why = str(res).split("with reason:", 1)[-1].strip()
        yield call("write_schedule", {"highlight_changes": {}, "status_updates": {r["notice_id"]: "제출 거절됨(미전송)"}}, "상태: 거절")
        reason = f"사용자가 [거절] → send_submission 미실행. 사유: {why}"
        yield call("write_log", {"decision": "rejected", "reason": reason, "evidence": []}, "거절 사유 기록")
    yield call("write_todos", todos(T, len(T)), "완료")
    return reason


# ---------------- 서브에이전트 ----------------
KIND_KO = {"notice": "새 공고", "correction": "정정 공지", "reannounce": "재안내"}


def analyst_plan(p: dict):
    doc = j((yield call("read_document", {"path": p["path"]}, "공고 원문을 쪽 단위로 읽는다.")))
    parsed = rules.parse_notice(doc_text(doc), p["path"])
    parsed["hash"] = doc["hash"]
    st = j((yield call("read_requirements", {"notice_id": parsed["notice_id"] or ""},
                       f"공고번호 {parsed['notice_id']}의 이전 상태를 읽어 비교한다.")))
    old = st.get("requirements")
    d = rules.diff_requirements(old, parsed)
    after = rules.requirements_from_notice(parsed) if d["is_new"] else rules.apply_changes(old, parsed, d["changes"])
    return json.dumps({"notice_id": parsed["notice_id"], "kind": parsed["kind"], "kind_ko": KIND_KO[parsed["kind"]],
                       "is_new": d["is_new"], "changes": d["changes"], "unchanged": d["unchanged"],
                       "requirements_after": after}, ensure_ascii=False)


def reviewer_plan(p: dict):
    att = j((yield call("inspect_attachment", {"path": p["draft_path"]}, "첨부 메타데이터(파일명·용량·서류 묶음)를 확인한다.")))
    nid = p.get("notice_id") or att["contest_id"]
    doc = j((yield call("read_document", {"path": p["draft_path"]}, "초안 원문을 쪽 단위로 읽는다.")))
    st = j((yield call("read_requirements", {"notice_id": nid}, "대조할 요구사항(최신 정정 반영본)을 읽는다.")))
    prof = j((yield call("read_profile", {}, "블라인드 점검용 개인 식별 정보와 일정 선호를 읽는다.")))
    req = st["requirements"]
    items = rules.check_draft(req, doc_text(doc), p["draft_path"], att, prof["profile"], _event_now(p), prof["calendar"])
    title = f"제출 전 체크리스트 — {rules.short_title(req['title'])} / {att['original_filename']}"
    return json.dumps({"notice_id": nid, "title": title, "filename": att["original_filename"], "items": items,
                       "summary": rules.summarize(items), "actions": rules.action_plan(items, req, prof["profile"]),
                       "checklist_md": rules.render_checklist(f"{rules.short_title(req['title'])} / {att['original_filename']}", items)},
                      ensure_ascii=False)


def _event_now(p: dict) -> datetime:
    return datetime.fromisoformat(p["now"])  # 이벤트 수신 시각(RulePolicyModel.now가 채움)


def reply_plan(p: dict):
    st = j((yield call("read_requirements", {"notice_id": p["notice_id"]}, "정정 반영된 요구사항과 문의처를 읽는다.")))
    prof = j((yield call("read_profile", {}, "회신 말투 선호(정중·짧게)와 팀명을 읽는다.")))
    d = rules.reply_draft(st["requirements"], p["changes"], prof["profile"])
    return json.dumps({"reply": d, "markdown": rules.render_reply(d) if d else None}, ensure_ascii=False)


PLANS = {"orchestrator": orchestrator_plan, "notice-analyst": analyst_plan, "draft-reviewer": reviewer_plan, "reply-writer": reply_plan}


class RulePolicyModel(BaseChatModel):
    """LLM 대신 PLANS[role] 절차를 재생하는 결정적 채팅 모델(모델 API 호출 없음)."""

    role: str = "orchestrator"
    now: str = ""  # 이벤트 수신 시각(서브에이전트에 전달)

    @property
    def _llm_type(self) -> str:
        return "rule-policy"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        human = next(m for m in messages if isinstance(m, HumanMessage))
        text = human.content if isinstance(human.content, str) else json.dumps(human.content, ensure_ascii=False)
        payload = payload_of(text)
        if self.now and "now" not in payload:
            payload["now"] = self.now
        results = [m.content for m in messages if isinstance(m, ToolMessage)]
        gen = PLANS[self.role](payload)
        try:
            action = next(gen)
            for r in results:
                action = gen.send(r)
        except StopIteration as stop:
            msg = AIMessage(content=stop.value or "")
        else:
            _, name, args, thought = action
            msg = AIMessage(content=thought, tool_calls=[{"name": name, "args": args, "id": f"{self.role}-{len(results)}", "type": "tool_call"}])
        return ChatResult(generations=[ChatGeneration(message=msg)])
