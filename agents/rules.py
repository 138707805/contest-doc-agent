"""결정적 규칙 엔진: 공고문 파싱 · 이전 상태와 비교(diff) · 초안 점검 · 일정표.

LLM 없이도 같은 판단을 재현하기 위한 코드다. 정책 모델(policy.py)이 이 함수들로
"모델의 판단"을 대신하고, 웹앱의 브라우저 점검(web/src/lib/rules.ts)도 같은 규칙을 쓴다.
모든 판단 결과에는 근거(문서·쪽·줄·인용 문장)가 붙는다.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
PAGE_RE = re.compile(r"^=== (\d+)쪽 ===$")
DATE_RE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일(?:\([^)]*\))?\s*(\d{1,2}):(\d{2})")
DOC_ITEM_RE = re.compile(r"^(?:-|추가\s*—)\s*(.+?)\s*\[(필수|선택)\]")
PLACEHOLDERS = {"팀명", "작품명", "성명", "접수번호"}
FORBIDDEN_TERMS = ["성명", "소속", "학교", "연락처"]
FIELD_LABELS = {
    "deadline": "접수 마감",
    "page_limit": "분량",
    "size_limit_mb": "파일 용량",
    "file_format": "제출 형식",
    "filename_rule": "파일명 규칙",
    "destination": "제출처",
    "form_version": "양식 버전",
    "blind": "블라인드 심사",
    "privacy": "개인정보 기재 제한",
    "contact": "문의처",
}


# ---------- 문서 ----------
def normalize(text: str) -> str:
    lines = [ln.rstrip() for ln in text.strip().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def doc_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()[:16]


def split_pages(text: str) -> list[dict]:
    """'=== N쪽 ===' 구분자로 나눈 쪽 목록. 각 줄은 (쪽 안 줄 번호, 내용)."""
    pages: list[dict] = []
    cur = None
    for raw in normalize(text).splitlines():
        m = PAGE_RE.match(raw.strip())
        if m:
            cur = {"page": int(m.group(1)), "lines": []}
            pages.append(cur)
        elif cur is not None:
            cur["lines"].append(raw)
    return pages


def _ev(doc: str, page: int, line_no: int, line: str) -> dict:
    return {"doc": doc, "page": page, "line": line_no, "quote": line.strip()}


def _value_after(line: str, key: str) -> str:
    return line.split(key, 1)[1].lstrip(" :：").strip()


# ---------- 공고문 파싱 ----------
def parse_notice(text: str, doc: str) -> dict:
    """공고문/정정/재안내 원문 → 요구사항 필드 + 근거."""
    pages = split_pages(text)
    title = pages[0]["lines"][0].strip() if pages and pages[0]["lines"] else ""
    kind = "correction" if "정정" in title else "reannounce" if "재안내" in title else "notice"
    out: dict = {"doc": doc, "title": title, "kind": kind, "notice_id": None, "fields": {}, "docs": [], "hash": doc_hash(text)}
    for pg in pages:
        for i, line in enumerate(pg["lines"], 1):
            s = line.strip()
            ev = _ev(doc, pg["page"], i, line)
            if out["notice_id"] is None and (m := re.search(r"공고번호:\s*([A-Z]+-\d{4}-\d{3})", s)):
                out["notice_id"] = m.group(1)
            if "변경 전" in s:  # 옛 값은 비교 근거로만 쓰고 새 값으로 읽지 않는다
                continue
            f = out["fields"]
            if "접수 마감" in s and (m := DATE_RE.search(s)):
                y, mo, d, hh, mm = map(int, m.groups())
                f["deadline"] = {"value": f"{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mm:02d}:00+09:00", "evidence": ev}
            elif s.startswith("분량") and (m := re.search(r"(\S+?)\s*A4\s*(\d+)\s*(?:쪽|매)\s*이내", s)):
                f["page_limit"] = {"value": {"doc": m.group(1).split(":")[-1].strip(), "pages": int(m.group(2))}, "evidence": ev}
            elif s.startswith("파일 용량") and (m := re.search(r"(\d+)\s*MB\s*이하", s)):
                f["size_limit_mb"] = {"value": int(m.group(1)), "evidence": ev}
            elif s.startswith("제출 형식"):
                f["file_format"] = {"value": _value_after(s, "제출 형식").split()[0], "evidence": ev}
            elif s.startswith("파일명 규칙"):
                f["filename_rule"] = {"value": _value_after(s, "파일명 규칙").split()[0], "evidence": ev}
            elif s.startswith("양식 버전") or "양식 버전:" in s:
                f["form_version"] = {"value": re.search(r"양식 버전:\s*(v\d+)", s).group(1), "evidence": ev}
            elif s.startswith("제출 방법"):
                if m := re.search(r"[\w.+-]+@[\w.-]+", s):
                    dest = {"channel": "email", "address": m.group(0)}
                elif m := re.search(r"https?://\S+?(?=\)|\s|$)", s):
                    dest = {"channel": "portal", "address": m.group(0)}
                else:
                    dest = {"channel": "unknown", "address": _value_after(s, "제출 방법")}
                f["destination"] = {"value": dest, "evidence": ev}
            elif s.startswith("문의:") and (m := re.search(r"[\w.+-]+@[\w.-]+", s)):
                f["contact"] = {"value": m.group(0), "evidence": ev}
            elif s.startswith("블라인드 심사") or s.startswith("개인정보 기재 제한"):
                key = "blind" if s.startswith("블라인드") else "privacy"
                body = _value_after(s, "블라인드 심사" if key == "blind" else "개인정보 기재 제한")
                f[key] = {"value": {"forbidden": [t for t in FORBIDDEN_TERMS if t in body],
                                    "filename_too": "파일명" in body},
                          "evidence": ev}
            if m := DOC_ITEM_RE.match(s):
                name = m.group(1).strip()
                out["docs"].append({"name": name, "required": m.group(2) == "필수", "evidence": ev})
    return out


def doc_key(name: str) -> str:
    """'참가 신청서(양식 v2)' → '참가 신청서' : 서류 동일성 비교 키."""
    return re.sub(r"\s*\(.*?\)\s*", "", name).strip()


# ---------- 이전 상태와 비교 ----------
def _same(a, b) -> bool:
    return a == b


def diff_requirements(old: dict | None, parsed: dict) -> dict:
    """저장된 요구사항(old)과 새 문서(parsed) 비교.

    정정·재안내 문서는 '언급된 항목만' 비교한다(언급 안 된 항목은 기존 유지).
    반환: {changes: [...], unchanged: [...], is_new: bool}
    """
    if old is None:
        return {"is_new": True, "changes": [], "unchanged": []}
    changes, unchanged = [], []
    for key, nv in parsed["fields"].items():
        ov = old["fields"].get(key)
        if ov is not None and _same(ov["value"], nv["value"]):
            unchanged.append({"field": key, "label": FIELD_LABELS[key], "value": nv["value"], "evidence": nv["evidence"]})
        else:
            changes.append({"field": key, "label": FIELD_LABELS[key], "old": ov["value"] if ov else None,
                            "new": nv["value"], "evidence": nv["evidence"],
                            "old_evidence": ov["evidence"] if ov else None})
    old_docs = {doc_key(d["name"]): d for d in old["docs"]}
    for d in parsed["docs"]:
        k = doc_key(d["name"])
        if k not in old_docs:
            changes.append({"field": "docs", "label": "제출 서류 추가", "old": None, "new": d["name"], "evidence": d["evidence"], "old_evidence": None})
        elif old_docs[k]["name"] != d["name"] or old_docs[k]["required"] != d["required"]:
            changes.append({"field": "docs", "label": "제출 서류 변경", "old": old_docs[k]["name"], "new": d["name"],
                            "evidence": d["evidence"], "old_evidence": old_docs[k]["evidence"]})
        else:
            unchanged.append({"field": "docs", "label": "제출 서류", "value": d["name"], "evidence": d["evidence"]})
    if parsed["kind"] == "notice":  # 전체 공고 재수신이면 빠진 서류도 변경
        new_keys = {doc_key(d["name"]) for d in parsed["docs"]}
        for k, d in old_docs.items():
            if k not in new_keys:
                changes.append({"field": "docs", "label": "제출 서류 삭제", "old": d["name"], "new": None, "evidence": None, "old_evidence": d["evidence"]})
    return {"is_new": False, "changes": changes, "unchanged": unchanged}


def apply_changes(old: dict, parsed: dict, changes: list[dict]) -> dict:
    """실제로 바뀐 항목만 반영한 새 요구사항."""
    new = {**old, "fields": dict(old["fields"]), "docs": list(old["docs"]), "sources": list(old.get("sources", []))}
    for c in changes:
        if c["field"] == "docs":
            if c["old"] is not None:
                new["docs"] = [d for d in new["docs"] if doc_key(d["name"]) != doc_key(c["old"])]
            if c["new"] is not None:
                new["docs"].append(next(d for d in parsed["docs"] if d["name"] == c["new"]))
        else:
            new["fields"][c["field"]] = parsed["fields"][c["field"]]
            if c["field"] == "form_version" and c["old"]:  # 서류 이름 속 양식 버전도 함께 갱신
                new["docs"] = [{**d, "name": d["name"].replace(f"양식 {c['old']}", f"양식 {c['new']}")} for d in new["docs"]]
    new["sources"].append({"doc": parsed["doc"], "hash": parsed["hash"], "kind": parsed["kind"]})
    return new


def short_title(title: str) -> str:
    return re.sub(r"\s*(참가자 모집 공고|공고)$", "", title.split(" — ")[0]).strip()


def requirements_from_notice(parsed: dict) -> dict:
    return {"notice_id": parsed["notice_id"], "title": parsed["title"], "fields": parsed["fields"],
            "docs": parsed["docs"], "sources": [{"doc": parsed["doc"], "hash": parsed["hash"], "kind": parsed["kind"]}]}


# ---------- 일정 ----------
def parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def deadline_plan(req: dict, now: datetime, profile: dict, calendar: dict) -> dict:
    dl = parse_dt(req["fields"]["deadline"]["value"])
    buffer_days = profile["preferences"]["buffer_days"]
    target = (dl - timedelta(days=buffer_days)).date()
    conflicts = [e for e in calendar["events"]
                 if date.fromisoformat(e["start"]) <= dl.date() and date.fromisoformat(e["end"]) >= target]
    return {"deadline": dl.isoformat(), "target": target.isoformat(), "d_day": (dl.date() - now.date()).days,
            "conflicts": conflicts}


# ---------- 초안 점검 ----------
def filename_regex(rule: str) -> re.Pattern:
    stem, _, ext = rule.rpartition(".")
    parts = [r"[^_]+" if p in PLACEHOLDERS else re.escape(p) for p in stem.split("_")]
    return re.compile("^" + "_".join(parts) + r"\." + re.escape(ext) + "$", re.IGNORECASE)


def _term_patterns(term: str, profile: dict) -> list[str]:
    if term == "성명":
        return [profile["name"]]
    if term == "소속":
        return [profile["affiliation"]]
    if term == "학교":
        return [profile["school"], *profile.get("school_aliases", [])]
    return []


CONTACT_RE = re.compile(r"01\d-?\d{3,4}-?\d{4}|[\w.+-]+@[\w-]+\.[\w.]+")


def find_personal_info(text: str, doc: str, terms: list[str], profile: dict) -> list[dict]:
    hits = []
    for pg in split_pages(text):
        for i, line in enumerate(pg["lines"], 1):
            found = [t for t in terms for p in _term_patterns(t, profile) if p and p in line]
            if "연락처" in terms and CONTACT_RE.search(line):
                found.append("연락처")
            if found:
                hits.append({**_ev(doc, pg["page"], i, line), "terms": sorted(set(found))})
    return hits


def check_draft(req: dict, draft_text: str, draft_doc: str, meta: dict, profile: dict, now: datetime, calendar: dict) -> list[dict]:
    """요구사항 대조 체크리스트. status: pass(통과) / warn(주의) / risk(위험)."""
    F = req["fields"]
    items: list[dict] = []

    def add(id_, label, status, detail, evidence):
        items.append({"id": id_, "label": label, "status": status, "detail": detail, "evidence": [e for e in evidence if e]})

    bundle_keys = {doc_key(b): b for b in meta["bundle"]}
    for d in req["docs"]:
        k = doc_key(d["name"])
        if k in bundle_keys:
            add(f"doc:{k}", f"필수 서류 — {d['name']}" if d["required"] else f"선택 서류 — {d['name']}", "pass", f"첨부됨: {bundle_keys[k]}", [d["evidence"]])
        elif d["required"]:
            add(f"doc:{k}", f"필수 서류 — {d['name']}", "risk", "제출 묶음에 없음 → 누락", [d["evidence"]])
        else:
            add(f"doc:{k}", f"선택 서류 — {d['name']}", "pass", "선택 서류(미첨부 가능)", [d["evidence"]])

    pages = split_pages(draft_text)
    if pl := F.get("page_limit"):
        n, lim = len(pages), pl["value"]["pages"]
        last = pages[-1] if pages else None
        draft_ev = _ev(draft_doc, last["page"], 1, last["lines"][0]) if last and last["lines"] else None
        add("page_limit", f"분량 — {pl['value']['doc']} {lim}쪽 이내", "risk" if n > lim else "pass",
            f"현재 {n}쪽" + (f" → {n - lim}쪽 초과" if n > lim else ""), [pl["evidence"], draft_ev if n > lim else None])

    if sl := F.get("size_limit_mb"):
        mb = meta["size_bytes"] / 1024 / 1024
        lim = sl["value"]
        st = "risk" if mb > lim else "warn" if mb > lim * 0.9 else "pass"
        add("size", f"파일 용량 — {lim}MB 이하", st, f"현재 {mb:.1f}MB", [sl["evidence"]])

    if ff := F.get("file_format"):
        ok = meta["format"].upper() == ff["value"].upper() and meta["original_filename"].lower().endswith("." + ff["value"].lower())
        add("format", f"제출 형식 — {ff['value']}", "pass" if ok else "risk", f"현재 {meta['format']} ({meta['original_filename']})", [ff["evidence"]])

    if fr := F.get("filename_rule"):
        fname = meta["original_filename"]
        ok = bool(filename_regex(fr["value"]).match(fname))
        team_ok = "팀명" not in fr["value"] or profile["team_name"] in fname
        st = "pass" if ok and team_ok else "risk" if not ok else "warn"
        add("filename", f"파일명 규칙 — {fr['value']}", st,
            f"현재 「{fname}」" + ("" if ok else " → 규칙과 형식이 다름") + ("" if team_ok else f" → 팀명 「{profile['team_name']}」 없음"), [fr["evidence"]])

    for key in ("blind", "privacy"):
        rule = F.get(key)
        if not rule:
            continue
        terms = rule["value"]["forbidden"]
        hits = find_personal_info(draft_text, draft_doc, terms, profile)
        label = "블라인드 — 본문에 " + "·".join(terms) + " 노출 금지" if key == "blind" else "개인정보 — 본문에 " + "·".join(terms) + " 기재 금지"
        detail = (f"{len(hits)}곳에서 발견: " + ", ".join(f"{h['page']}쪽({'·'.join(h['terms'])})" for h in hits[:6])) if hits else "발견되지 않음"
        add(f"{key}:body", label, "risk" if hits else "pass", detail, [rule["evidence"], *hits[:4]])
        if key == "blind" and rule["value"]["filename_too"]:
            fname = meta["original_filename"]
            fhits = [t for t in terms for p in _term_patterns(t, profile) if p and p in fname]
            add("blind:filename", "블라인드 — 파일명에 " + "·".join(terms) + " 노출 금지", "risk" if fhits else "pass",
                f"파일명에 {'·'.join(sorted(set(fhits)))} 포함" if fhits else "파일명에 개인 식별 정보 없음", [rule["evidence"]])

    if fv := F.get("form_version"):
        app = next((b for b in meta["bundle"] if doc_key(b) == "참가 신청서"), None)
        used = re.search(r"v\d+", app).group(0) if app and re.search(r"v\d+", app) else None
        st = "pass" if used == fv["value"] else "risk"
        add("form_version", f"양식 버전 — {fv['value']}", st, f"첨부 신청서 양식: {used or '확인 불가'}", [fv["evidence"]])

    if dest := F.get("destination"):
        v = dest["value"]
        add("destination", "제출처 확인", "pass", f"{'이메일' if v['channel'] == 'email' else '누리집 업로드'}: {v['address']}", [dest["evidence"]])

    if F.get("deadline"):
        plan = deadline_plan(req, now, profile, calendar)
        dl = parse_dt(plan["deadline"])
        if now > dl:
            st, detail = "risk", "마감이 지났음"
        elif plan["conflicts"] or now.date() > date.fromisoformat(plan["target"]):
            st = "warn"
            detail = f"내 목표일 {plan['target']}(마감 {profile['preferences']['buffer_days']}일 전)" + \
                     "".join(f" · 일정 충돌: {c['title']} {c['start']}~{c['end']}" for c in plan["conflicts"])
        else:
            st, detail = "pass", f"내 목표일 {plan['target']}까지 여유 있음"
        add("deadline", "마감 여유", st, f"마감 {dl.strftime('%Y-%m-%d %H:%M')} · D-{plan['d_day']} · {detail}", [F["deadline"]["evidence"]])
    return items


def summarize(items: list[dict]) -> dict:
    c = {s: sum(1 for i in items if i["status"] == s) for s in ("pass", "warn", "risk")}
    c["verdict"] = "risk" if c["risk"] else "warn" if c["warn"] else "pass"
    return c


def requirement_checklist(req: dict, now: datetime, profile: dict, calendar: dict) -> list[dict]:
    """공고 도착 직후: 준비해야 할 항목 체크리스트(초안이 아직 없으므로 '준비 필요/주의'만)."""
    items = []
    for d in req["docs"]:
        items.append({"id": f"doc:{doc_key(d['name'])}", "label": f"{'필수' if d['required'] else '선택'} 서류 — {d['name']}",
                      "status": "warn" if d["required"] else "pass", "detail": "준비 필요" if d["required"] else "선택(필요 시)", "evidence": [d["evidence"]]})
    for key, fld in req["fields"].items():
        if key in ("deadline", "contact"):
            continue
        v = fld["value"]
        text = {"page_limit": lambda: f"{v['doc']} {v['pages']}쪽 이내로 작성", "size_limit_mb": lambda: f"파일당 {v}MB 이하",
                "file_format": lambda: f"{v} 형식으로 변환", "filename_rule": lambda: f"「{v}」 → 예: {v.replace('팀명', profile['team_name'])}",
                "destination": lambda: f"{v['channel']}: {v['address']}", "form_version": lambda: f"양식 {v} 사용",
                "blind": lambda: f"{'·'.join(v['forbidden'])} 노출 금지" + (" (파일명 포함)" if v['filename_too'] else ""),
                "privacy": lambda: f"{'·'.join(v['forbidden'])} 기재 금지"}[key]()
        st = "warn" if key in ("blind", "privacy") and profile["preferences"].get("blind_strict") else "pass"
        items.append({"id": key, "label": FIELD_LABELS[key], "status": st, "detail": text, "evidence": [fld["evidence"]]})
    plan = deadline_plan(req, now, profile, calendar)
    items.append({"id": "deadline", "label": "마감 여유", "status": "warn" if plan["conflicts"] else "pass",
                  "detail": f"마감 {plan['deadline'][:16].replace('T', ' ')} · 내 목표일 {plan['target']}" +
                            "".join(f" · 일정 충돌: {c['title']} {c['start']}~{c['end']}" for c in plan["conflicts"]),
                  "evidence": [req["fields"]["deadline"]["evidence"]]})
    return items


def build_schedule(store: dict, now: datetime, profile: dict, calendar: dict, changes: dict | None = None, statuses: dict | None = None) -> list[dict]:
    """일정표 행 목록. changes: {notice_id: [변경 항목]} 이번 이벤트로 바뀐 것 표시."""
    rows = []
    for nid, req in store["contests"].items():
        plan = deadline_plan(req, now, profile, calendar)
        ch = (changes or {}).get(nid, [])
        rows.append({"notice_id": nid, "title": short_title(req["title"]),
                     "deadline": plan["deadline"], "target": plan["target"], "d_day": plan["d_day"],
                     "conflicts": [c["title"] for c in plan["conflicts"]],
                     "status": (statuses or {}).get(nid, store.get("status", {}).get(nid, "준비 중")),
                     "changes": [{"label": c["label"], "old": c["old"], "new": c["new"]} for c in ch]})
    return sorted(rows, key=lambda r: r["deadline"])


# ---------- 렌더링(바로 복사해 쓰는 결과물) ----------
STATUS_KO = {"pass": "통과", "warn": "주의", "risk": "위험"}
MARK = {"pass": "✅", "warn": "⚠️", "risk": "⛔"}


def fmt_field(field: str, v) -> str:
    return f"{v}MB" if field == "size_limit_mb" and v is not None else fmt_value(v)


def fmt_value(v) -> str:
    if isinstance(v, dict):
        if "pages" in v:
            return f"{v['doc']} {v['pages']}쪽"
        if "address" in v:
            return f"{v['channel']} {v['address']}"
        if "forbidden" in v:
            return "·".join(v["forbidden"])
    if isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}T", v):
        return v[:16].replace("T", " ")
    return "없음" if v is None else str(v)


def render_checklist(title: str, items: list[dict]) -> str:
    s = summarize(items)
    out = [f"## 제출 전 체크리스트 — {title}", f"판정: {MARK[s['verdict']]} {STATUS_KO[s['verdict']]} (통과 {s['pass']} · 주의 {s['warn']} · 위험 {s['risk']})", ""]
    for i in items:
        out.append(f"- [{'x' if i['status'] == 'pass' else ' '}] {MARK[i['status']]} **{STATUS_KO[i['status']]}** {i['label']} — {i['detail']}")
        for e in i["evidence"][:2]:
            out.append(f"  - 근거: {e['doc']} {e['page']}쪽 「{e['quote']}」")
    return "\n".join(out)


def render_schedule(rows: list[dict]) -> str:
    out = ["## 마감·제출 일정표", "", "| 공모전 | 마감 | 내 목표일 | D-day | 상태 | 이번 변경 |", "|---|---|---|---|---|---|"]
    for r in rows:
        ch = "<br>".join(f"**{c['label']}**: {fmt_value(c['old'])} → {fmt_value(c['new'])}" for c in r["changes"]) or "—"
        warn = f" ⚠️ {', '.join(r['conflicts'])}" if r["conflicts"] else ""
        out.append(f"| {r['title']} | {fmt_value(r['deadline'])} | {r['target']}{warn} | D-{r['d_day']} | {r['status']} | {ch} |")
    return "\n".join(out)


def action_plan(items: list[dict], req: dict, profile: dict) -> list[str]:
    """위험·주의 항목별 조치안."""
    acts = []
    for i in items:
        if i["status"] == "pass":
            continue
        k = i["id"]
        if k.startswith("doc:"):
            acts.append(f"{i['label'].split(' — ')[1]}를 작성해 제출 묶음에 추가")
        elif k == "page_limit":
            acts.append(f"부록·팀 소개 쪽을 빼서 {req['fields']['page_limit']['value']['pages']}쪽 이내로 줄이기")
        elif k == "size":
            acts.append("PDF 이미지 해상도를 150dpi로 낮춰 다시 내보내기")
        elif k == "filename":
            acts.append(f"파일명을 「{req['fields']['filename_rule']['value'].replace('팀명', profile['team_name']).replace('작품명', '빗물지도')}」로 변경")
        elif k.startswith("blind") or k.startswith("privacy"):
            acts.append(f"{i['label'].split(' — ')[0]} 위반 문장 삭제·익명화: " + i["detail"])
        elif k == "form_version":
            acts.append(f"참가 신청서를 양식 {req['fields']['form_version']['value']}로 다시 작성")
        elif k == "deadline":
            acts.append("일정 충돌 전에 끝내도록 목표일을 캘린더에 고정")
    return acts


def reply_draft(req: dict, changes: list[dict], profile: dict) -> dict | None:
    """정정 공지에 대해 사용자가 확인해야 할 문의 초안. 문의할 것이 없으면 None."""
    fv = next((c for c in changes if c["field"] == "form_version"), None)
    if not fv:
        return None
    help_addr = req["fields"]["contact"]["value"] if req["fields"].get("contact") else req["fields"]["destination"]["value"]["address"]
    dl = next((c for c in changes if c["field"] == "deadline"), None)
    body = [
        "안녕하세요, 제출 준비 중인 참가자입니다.",
        f"정정 공지의 「{fv['evidence']['quote']}」 안내를 확인했습니다.",
        f"정정 전 양식({fv['old'] or '기존 양식'})으로 이미 작성한 신청서는 {fv['new']} 양식으로 옮겨 다시 작성해야 하는지, 내용이 같으면 그대로 인정되는지 여쭙니다.",
    ]
    if dl:
        body.append(f"아울러 연장된 마감({fmt_value(dl['new'])})이 이메일 수신 시각 기준인지 확인 부탁드립니다.")
    body += ["답변 주시면 맞춰 준비하겠습니다. 감사합니다.", f"{profile['team_name']} 드림"]
    return {"to": help_addr, "subject": f"[문의] {short_title(req['title'])} 정정 공지 신청서 양식 관련",
            "body": "\n".join(body), "evidence": [c["evidence"] for c in (fv, dl) if c]}


def render_reply(d: dict) -> str:
    ev = "\n".join(f"- 근거: {e['doc']} {e['page']}쪽 「{e['quote']}」" for e in d["evidence"])
    return f"## 문의 메일 초안 (발송 전 승인 필요)\n받는 사람: {d['to']}\n제목: {d['subject']}\n\n{d['body']}\n\n{ev}"
