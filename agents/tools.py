"""Deep Agents 커스텀 도구.

읽기 도구(원문·이전 상태 확인)와 쓰기 도구(요구사항 저장소·일정표·결과물·기록),
그리고 승인 없이는 실행되지 않는 외부 전송 도구(send_submission).
모든 도구는 JSON 문자열을 돌려주고, 실행 기록은 RunContext(CURRENT)에 쌓인다.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Literal

from langchain_core.tools import tool

from . import rules
from .workspace import CURRENT, EXAMPLE, RUNTIME, dump_json, load_json, load_store, safe_example_path, save_store


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _now() -> datetime:
    return datetime.fromisoformat(CURRENT.get().event["received_at"])


# ---------- LLM 분석 결과 검증(저장 전 스키마 확인) ----------
_ALLOWED_CHANNELS = {"email", "portal", "unknown"}


def _bad_evidence(ev) -> str | None:
    if not isinstance(ev, dict):
        return "evidence가 객체가 아니다"
    if not isinstance(ev.get("doc"), str) or not ev.get("doc"):
        return "evidence.doc이 없다"
    if not isinstance(ev.get("page"), int):
        return "evidence.page가 정수가 아니다"
    if not isinstance(ev.get("quote"), str) or not ev.get("quote").strip():
        return "evidence.quote가 비었다"
    if "line" in ev and ev["line"] is not None and not isinstance(ev["line"], int):
        return "evidence.line이 정수가 아니다"
    return None


def _validate_fields(fields) -> list[str]:
    """요구사항 fields 스키마를 검사해 오류 목록을 돌려준다. 빈 목록이면 통과."""
    errs: list[str] = []
    if not isinstance(fields, dict):
        return ["fields가 객체가 아니다"]
    if "deadline" not in fields:
        errs.append("fields.deadline이 없다")
    for key, fld in fields.items():
        if not isinstance(fld, dict) or "value" not in fld:
            errs.append(f"fields.{key}에 value가 없다")
            continue
        msg = _bad_evidence(fld.get("evidence"))
        if msg:
            errs.append(f"fields.{key}.{msg}")
        v = fld["value"]
        if key == "deadline":
            try:
                datetime.fromisoformat(str(v))
            except ValueError:
                errs.append(f"fields.deadline.value가 ISO 8601이 아니다: {v!r}")
        elif key == "page_limit":
            if not (isinstance(v, dict) and isinstance(v.get("doc"), str) and isinstance(v.get("pages"), int)):
                errs.append("fields.page_limit.value는 {doc, pages(정수)}여야 한다")
        elif key == "size_limit_mb":
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                errs.append("fields.size_limit_mb.value는 숫자여야 한다")
        elif key in ("file_format", "filename_rule", "contact"):
            if not isinstance(v, str) or not v:
                errs.append(f"fields.{key}.value는 문자열이어야 한다")
        elif key == "form_version":
            if not isinstance(v, str) or not v:
                errs.append("fields.form_version.value는 문자열이어야 한다")
        elif key == "destination":
            if not (isinstance(v, dict) and v.get("channel") in _ALLOWED_CHANNELS and isinstance(v.get("address"), str)):
                errs.append("fields.destination.value는 {channel: email|portal|unknown, address: 문자열}이어야 한다")
        elif key in ("blind", "privacy"):
            if not (isinstance(v, dict) and isinstance(v.get("forbidden"), list) and isinstance(v.get("filename_too"), bool)):
                errs.append(f"fields.{key}.value는 {{forbidden: 목록, filename_too: true|false}}여야 한다")
            elif not [x for x in v["forbidden"] if isinstance(x, str) and x.strip()]:
                errs.append(f"fields.{key}.value.forbidden이 비었다 — 문서에 해당 제한 문구가 없으면 fields에서 '{key}' 항목을 빼라")
    return errs


def _validate_docs(docs) -> list[str]:
    errs: list[str] = []
    if not isinstance(docs, list) or not docs:
        return ["docs가 비어 있다"]
    for i, d in enumerate(docs):
        if not isinstance(d, dict) or not isinstance(d.get("name"), str) or not d["name"].strip():
            errs.append(f"docs[{i}].name이 없다")
            continue
        if not isinstance(d.get("required"), bool):
            errs.append(f"docs[{i}].required가 true/false가 아니다")
        msg = _bad_evidence(d.get("evidence"))
        if msg:
            errs.append(f"docs[{i}].{msg}")
    return errs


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
    errs = _validate_fields((requirements or {}).get("fields")) + _validate_docs((requirements or {}).get("docs"))
    if not isinstance(requirements, dict) or not requirements.get("title"):
        errs.append("requirements.title이 없다")
    if errs:
        return _j({"ok": False, "error": "요구사항 형식 오류: " + "; ".join(errs[:8])})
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
    try:
        rows = rules.build_schedule(store, _now(), load_json(EXAMPLE / "profile.json"), load_json(EXAMPLE / "calendar.json"),
                                    highlight_changes)
    except (KeyError, TypeError, ValueError) as e:
        return _j({"ok": False, "error": f"일정표를 만들 수 없습니다(저장된 요구사항 형식 확인 필요): {type(e).__name__}: {e}"})
    store["status"].update(status_updates)
    save_store(store)
    dump_json(RUNTIME / "schedule.json", rows)
    ctx.deliverables["schedule"] = {"title": "마감·제출 일정표", "markdown": rules.render_schedule(rows), "rows": rows}
    ctx.state_writes.append({"store": "schedule", "status_updates": status_updates, "highlighted": list(highlight_changes)})
    return _j({"ok": True, "rows": len(rows)})


# ---------- LLM 모드 보조 도구 ----------
@tool
def write_requirements_from_analysis(analysis: dict, source_doc: str, source_hash: str) -> str:
    """공고 분석가(notice-analyst)가 낸 JSON 분석 결과를 요구사항 저장소에 저장한다.

    LLM이 판단한 추출·비교 결과(analysis)를 받아 기계적으로 저장만 한다. 형식이 틀리면 ok=false와
    오류 내용을 돌려주니, 그 내용을 보고 분석가를 다시 불러 고친 뒤 다시 호출한다.

    Args:
        analysis: {notice_id, title, kind, is_new, changes, unchanged, fields, docs}
        source_doc: 분석한 문서 경로(예: notices/B_nuri_correction_1.txt)
        source_hash: 그 문서의 정규화 해시(read_document 결과의 hash)
    """
    a = analysis if isinstance(analysis, dict) else {}
    nid = str(a.get("notice_id") or "").strip()
    title = str(a.get("title") or "").strip()
    errs: list[str] = []
    if not nid:
        errs.append("analysis.notice_id가 없다")
    if not title:
        errs.append("analysis.title이 없다")
    errs += _validate_fields(a.get("fields"))
    errs += _validate_docs(a.get("docs"))
    changes = a.get("changes") if isinstance(a.get("changes"), list) else []
    ctx = CURRENT.get()
    store = load_store()
    before = store["contests"].get(nid)
    # 정정 판정 검증: 이전 상태와 달라진 항목이 있는데 changes가 비어 있으면 저장하지 않고 다시 분석하게 한다.
    if before and not errs:
        diff = [k for k, v in a["fields"].items() if k not in before.get("fields", {}) or before["fields"].get(k, {}).get("value") != v.get("value")]
        old_docs = [d.get("name") for d in before.get("docs", [])]
        new_docs = [d.get("name") for d in a["docs"]]
        diff += [f"docs 추가: {n}" for n in new_docs if n not in old_docs] + [f"docs 삭제: {n}" for n in old_docs if n not in new_docs]
        if not isinstance(changes, list) or len(changes) == 0:
            if diff:
                errs.append("이전 상태와 달라진 항목이 있는데 changes가 비었다: " + ", ".join(diff[:10]) + " — 공고 분석가를 다시 불러 변경마다 {field, label, old, new, evidence, old_evidence}를 채워라")
        else:
            for i, c in enumerate(changes):
                if not isinstance(c, dict) or not c.get("label") or _bad_evidence(c.get("evidence")):
                    errs.append(f"changes[{i}]는 label과 evidence(doc·page·quote)를 가져야 한다")
                    break
    if errs:
        return _j({"ok": False, "error": "분석 결과 형식 오류: " + "; ".join(errs[:10])})
    kind = a.get("kind") if a.get("kind") in ("notice", "correction", "reannounce") else ("notice" if before is None else "correction")
    sources = list((before or {}).get("sources", [])) if before else []
    if not any(s.get("hash") == source_hash for s in sources):
        sources.append({"doc": source_doc, "hash": source_hash, "kind": kind})
    requirements = {"notice_id": nid, "title": title, "fields": a["fields"], "docs": a["docs"], "sources": sources}
    store["contests"][nid] = requirements
    store["processed"].append({"hash": source_hash, "doc": source_doc, "notice_id": nid, "at": ctx.event["received_at"]})
    store["status"].setdefault(nid, "준비 중")
    save_store(store)
    ctx.state_writes.append({"store": "requirements", "notice_id": nid, "created": before is None,
                             "changes": [{k: c.get(k) for k in ("label", "old", "new")} for c in changes]})
    for c in changes:
        ctx.add_evidence([c.get("evidence"), c.get("old_evidence")], f"{c.get('label')}: {rules.fmt_value(c.get('old'))} → {rules.fmt_value(c.get('new'))}")
    return _j({"ok": True, "notice_id": nid, "title": title, "created": before is None, "n_changes": len(changes),
               "n_fields": len(a["fields"]), "n_docs": len(a["docs"])})


@tool
def build_requirement_checklist(notice_id: str, title_suffix: str = "") -> str:
    """저장된 요구사항으로 '제출 전 체크리스트' 마크다운을 만든다(서식·마감/캘린더 충돌 계산 보조).

    공고 분석가가 추출한 요구사항을 사람이 읽는 체크리스트 문서로 바꾸는 역할만 한다. 판정(추출·변경 비교)은
    분석가 LLM이 이미 마쳤다. 결과의 title·markdown·evidence를 write_deliverable에 그대로 넘긴다.
    """
    ctx = CURRENT.get()
    store = load_store()
    req = store["contests"].get(notice_id)
    if not req:
        return _j({"ok": False, "error": f"저장된 요구사항이 없습니다: {notice_id}"})
    try:
        prof, cal = load_json(EXAMPLE / "profile.json"), load_json(EXAMPLE / "calendar.json")
        items = rules.requirement_checklist(req, _now(), prof, cal)
        short = rules.short_title(req["title"]) + (title_suffix or "")
        md = rules.render_checklist(short, items)
        ev, seen = [], set()
        for i in items:
            for e in i.get("evidence", []):
                k = (e.get("doc"), e.get("page"), e.get("quote"))
                if k not in seen:
                    seen.add(k)
                    ev.append(e)
        ctx.add_evidence(ev, f"요구사항 체크리스트 — {short}")
        return _j({"ok": True, "title": f"제출 전 체크리스트 — {short}", "markdown": md, "evidence": ev})
    except (KeyError, TypeError, ValueError) as e:
        return _j({"ok": False, "error": f"체크리스트를 만들 수 없습니다: {type(e).__name__}: {e}"})


@tool
def format_checklist(title: str, items: list[dict]) -> str:
    """검수자가 낸 항목 목록(items)을 '제출 전 체크리스트' 마크다운으로 서식화한다(판정은 하지 않는다).

    Args:
        title: 초안 검수자가 낸 제목(공모전 짧은 제목 / 파일명)
        items: [{id, label, status: pass|warn|risk, detail, evidence}] — 검수자 LLM이 판정한 항목
    """
    try:
        clean = []
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                return _j({"ok": False, "error": f"items[{i}]가 객체가 아니다"})
            st = it.get("status")
            if st not in ("pass", "warn", "risk"):
                return _j({"ok": False, "error": f"items[{i}].status는 pass|warn|risk 중 하나여야 한다: {st!r}"})
            evs = it.get("evidence") if isinstance(it.get("evidence"), list) else []
            clean.append({"id": str(it.get("id") or f"item{i + 1}"), "label": str(it.get("label") or ""),
                          "status": st, "detail": str(it.get("detail") or ""),
                          "evidence": [e for e in evs if isinstance(e, dict) and e.get("doc") and e.get("quote") is not None and e.get("page") is not None]})
        t = re.sub(r"^제출 전 체크리스트\s*—\s*", "", str(title or "").strip())
        return _j({"ok": True, "markdown": rules.render_checklist(t, clean), "summary": rules.summarize(clean)})
    except (KeyError, TypeError, ValueError) as e:
        return _j({"ok": False, "error": f"체크리스트 서식 오류: {type(e).__name__}: {e}"})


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
ORCHESTRATOR_TOOLS = [read_document, read_requirements, read_profile, write_requirements_from_analysis,
                      build_requirement_checklist, format_checklist, *WRITE_TOOLS, send_submission]
