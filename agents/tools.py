"""Deep Agents 커스텀 도구.

읽기 도구(원문·이전 상태 확인)와 쓰기 도구(요구사항 저장소·일정표·결과물·기록),
그리고 승인 없이는 실행되지 않는 외부 전송 도구(send_submission).
모든 도구는 JSON 문자열을 돌려주고, 실행 기록은 RunContext(CURRENT)에 쌓인다.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from langchain_core.tools import tool

from . import rules
from .workspace import CURRENT, EXAMPLE, RUNTIME, dump_json, load_json, load_store, safe_example_path, save_store


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _now() -> datetime:
    return datetime.fromisoformat(CURRENT.get().event["received_at"])


# ---------- 읽기 도구 ----------
@tool
def read_document(path: str) -> str:
    """example/ 아래 공고문·정정 공지·지원서 초안의 원문을 쪽 단위로 읽는다.

    Args:
        path: example/ 기준 상대 경로 (예: notices/A_greendata_2026.txt)
    반환: {path, hash(정규화 본문 해시), n_pages, pages:[{page, text}]}
    """
    text = safe_example_path(path).read_text(encoding="utf-8")
    pages = [{"page": p["page"], "text": "\n".join(p["lines"])} for p in rules.split_pages(text)]
    ctx = CURRENT.get()
    if path not in ctx.docs_read:
        ctx.docs_read.append(path)
    return _j({"path": path, "hash": rules.doc_hash(text), "n_pages": len(pages), "pages": pages})


@tool
def read_requirements(notice_id: str = "") -> str:
    """요구사항 저장소(이전 상태)를 읽는다. 이미 처리한 공지의 해시 목록도 함께 준다.

    Args:
        notice_id: 공고번호(예: NURI-2026-005). 비우면 전체 공모전 요약만.
    반환: {known_notice_ids, processed:[{hash, doc, notice_id, at}], requirements?(해당 공고), status?}
    """
    store = load_store()
    out = {"known_notice_ids": list(store["contests"]), "processed": store["processed"]}
    if notice_id:
        out["requirements"] = store["contests"].get(notice_id)
        out["status"] = store["status"].get(notice_id)
    return _j(out)


@tool
def read_profile() -> str:
    """사용자 프로필(목표·선호·블라인드 점검용 개인 식별 정보)과 캘린더를 읽는다."""
    return _j({"profile": load_json(EXAMPLE / "profile.json"), "calendar": load_json(EXAMPLE / "calendar.json")})


@tool
def inspect_attachment(path: str) -> str:
    """첨부 파일의 수신 메타데이터(원래 파일명·용량·형식·함께 제출할 서류 묶음)와 쪽수를 확인한다.

    Args:
        path: example/ 기준 초안 경로 (예: drafts/A_draft_v1.txt)
    """
    meta = load_json(EXAMPLE / "drafts" / "attachments.json").get(path.split("/")[-1])
    if meta is None:
        return _j({"error": f"첨부 메타데이터 없음: {path}"})
    n = len(rules.split_pages(safe_example_path(path).read_text(encoding="utf-8")))
    return _j({**meta, "path": path, "n_pages": n, "size_mb": round(meta["size_bytes"] / 1024 / 1024, 1)})


# ---------- 쓰기 도구 ----------
@tool
def write_requirements(notice_id: str, requirements: dict, applied_changes: list[dict], source_doc: str, source_hash: str) -> str:
    """요구사항 저장소에 공모전 요구사항을 쓴다. 실제로 바뀐 항목(applied_changes)만 반영된 결과여야 한다.

    Args:
        notice_id: 공고번호
        requirements: 반영 후 전체 요구사항 {notice_id, title, fields, docs, sources}
        applied_changes: 이번에 반영한 변경 목록 [{field, label, old, new, evidence}]
        source_doc: 근거가 된 문서 경로
        source_hash: 근거 문서의 정규화 해시(중복 판별용으로 처리 목록에 추가)
    """
    ctx = CURRENT.get()
    store = load_store()
    before = store["contests"].get(notice_id)
    store["contests"][notice_id] = requirements
    store["processed"].append({"hash": source_hash, "doc": source_doc, "notice_id": notice_id, "at": ctx.event["received_at"]})
    store["status"].setdefault(notice_id, "준비 중")
    save_store(store)
    ctx.state_writes.append({"store": "requirements", "notice_id": notice_id, "created": before is None,
                             "changes": [{k: c.get(k) for k in ("label", "old", "new")} for c in applied_changes]})
    for c in applied_changes:
        ctx.add_evidence([c.get("evidence"), c.get("old_evidence")], f"{c.get('label')}: {rules.fmt_value(c.get('old'))} → {rules.fmt_value(c.get('new'))}")
    return _j({"ok": True, "notice_id": notice_id, "created": before is None, "n_changes": len(applied_changes)})


@tool
def write_schedule(highlight_changes: dict[str, list[dict]], status_updates: dict[str, str]) -> str:
    """요구사항 저장소에서 마감·제출 일정표를 다시 만들고, 이번 이벤트로 바뀐 항목을 표시한다.

    Args:
        highlight_changes: {공고번호: [{label, old, new}]} 이번에 바뀐 항목(없으면 {})
        status_updates: {공고번호: 상태 문구} 상태 배지 갱신(없으면 {})
    """
    ctx = CURRENT.get()
    store = load_store()
    store["status"].update(status_updates)
    save_store(store)
    rows = rules.build_schedule(store, _now(), load_json(EXAMPLE / "profile.json"), load_json(EXAMPLE / "calendar.json"),
                                highlight_changes)
    dump_json(RUNTIME / "schedule.json", rows)
    ctx.deliverables["schedule"] = {"title": "마감·제출 일정표", "markdown": rules.render_schedule(rows), "rows": rows}
    ctx.state_writes.append({"store": "schedule", "status_updates": status_updates, "highlighted": list(highlight_changes)})
    return _j({"ok": True, "rows": len(rows)})


@tool
def write_deliverable(kind: Literal["checklist", "reply_draft", "action_plan"], title: str, markdown: str, evidence: list[dict]) -> str:
    """사용자가 바로 복사해 쓸 결과물(체크리스트·회신/문의 초안·조치안)을 저장한다. 근거 인용을 함께 넘긴다.

    Args:
        kind: checklist | reply_draft | action_plan
        title: 제목
        markdown: 본문(마크다운)
        evidence: [{doc, page, line, quote}] 근거 목록
    """
    ctx = CURRENT.get()
    ctx.deliverables[kind] = {"title": title, "markdown": markdown}
    ctx.add_evidence(evidence, title)
    (RUNTIME / "outputs").mkdir(parents=True, exist_ok=True)
    (RUNTIME / "outputs" / f"{ctx.event['id']}_{kind}.md").write_text(markdown, encoding="utf-8")
    return _j({"ok": True, "kind": kind})


@tool
def write_log(decision: Literal["acted", "silent", "hold", "rejected", "approved_executed", "pending"], reason: str, evidence: list[dict]) -> str:
    """판단 결과와 이유를 실행 기록에 남긴다. 침묵(중복·변경 없음)일 때도 반드시 이유를 남긴다.

    Args:
        decision: acted | silent | hold | rejected | approved_executed | pending
        reason: 한국어 한두 문장
        evidence: 판단 근거 [{doc, page, line, quote}]
    """
    ctx = CURRENT.get()
    ctx.notes.append({"decision": decision, "reason": reason})
    ctx.add_evidence(evidence, reason)
    return _j({"ok": True})


# ---------- 외부 전송(승인 필수) ----------
@tool
def send_submission(notice_id: str, channel: Literal["email", "portal"], destination: str, files: list[str], summary: str) -> str:
    """제출 메일 발송 / 포털 업로드. 외부로 나가는 행동이라 사람이 승인 카드에서 [승인]해야만 실행된다.

    이 데모 저장소에서는 실제 네트워크 전송 대신 runtime/outbox/ 에 전송 내역을 기록한다.
    """
    ctx = CURRENT.get()
    item = {"case": ctx.event["id"], "notice_id": notice_id, "channel": channel, "destination": destination,
            "files": files, "summary": summary, "executed_at": ctx.event["received_at"], "transport": "simulated-outbox"}
    dump_json(RUNTIME / "outbox" / f"{ctx.event['id']}_{notice_id}.json", item)
    ctx.executed.append(item)
    return _j({"ok": True, "sent": True, "transport": "simulated-outbox", "destination": destination})


READ_TOOLS = [read_document, read_requirements, read_profile, inspect_attachment]
WRITE_TOOLS = [write_requirements, write_schedule, write_deliverable, write_log]
ORCHESTRATOR_TOOLS = [read_document, read_requirements, read_profile, *WRITE_TOOLS, send_submission]
