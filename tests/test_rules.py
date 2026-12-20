import json
from datetime import datetime

from agents import rules as R
from agents.workspace import EXAMPLE, SEED, build_seed, load_json

P = load_json(EXAMPLE / "profile.json")
CAL = load_json(EXAMPLE / "calendar.json")
META = load_json(EXAMPLE / "drafts" / "attachments.json")
NOW = datetime.fromisoformat("2026-12-20T21:30:00+09:00")


def rd(p):
    return (EXAMPLE / p).read_text(encoding="utf-8")


def parse(p):
    return R.parse_notice(rd(p), p)


def test_seed_matches_parser():
    assert load_json(SEED) == build_seed()


def test_parse_notice_fields_with_evidence():
    a = parse("notices/A_greendata_2026.txt")
    f = a["fields"]
    assert a["notice_id"] == "HB-2026-031" and a["kind"] == "notice"
    assert f["deadline"]["value"] == "2027-01-15T18:00:00+09:00"
    assert f["page_limit"]["value"] == {"doc": "기획서", "pages": 10}
    assert f["size_limit_mb"]["value"] == 20
    assert f["destination"]["value"]["channel"] == "portal"
    assert f["blind"]["value"] == {"forbidden": ["성명", "소속", "학교"], "filename_too": True}
    assert f["deadline"]["evidence"]["page"] == 1 and "접수 마감" in f["deadline"]["evidence"]["quote"]
    assert [d["required"] for d in a["docs"]] == [True, True, True, False]


def test_correction_applies_only_real_changes():
    old = R.requirements_from_notice(parse("notices/B_nuri_challenge.txt"))
    corr = parse("notices/B_nuri_correction_1.txt")
    d = R.diff_requirements(old, corr)
    assert {c["label"] for c in d["changes"]} == {"접수 마감", "양식 버전", "제출 서류 추가"}
    assert [u["label"] for u in d["unchanged"]] == ["파일 용량"]  # 재안내된 용량은 반영하지 않음
    dl = next(c for c in d["changes"] if c["field"] == "deadline")
    assert dl["old"] == "2026-12-28T23:59:00+09:00" and dl["new"] == "2027-01-04T23:59:00+09:00"
    new = R.apply_changes(old, corr, d["changes"])
    assert new["fields"]["form_version"]["value"] == "v2"
    assert any(x["name"] == "참가 신청서(양식 v2)" for x in new["docs"])
    assert new["fields"]["page_limit"] == old["fields"]["page_limit"]  # 언급 안 된 항목 유지


def test_duplicate_hash_ignores_whitespace():
    assert R.doc_hash(rd("notices/B_nuri_correction_1.txt")) == R.doc_hash(rd("notices/FW_B_nuri_correction_1.txt"))
    assert R.doc_hash(rd("notices/B_nuri_correction_1.txt")) != R.doc_hash(rd("notices/B_nuri_challenge.txt"))


def test_reannounce_without_change_is_empty_diff():
    old = R.requirements_from_notice(parse("notices/C_starlight_film.txt"))
    d = R.diff_requirements(old, parse("notices/C_starlight_reannounce.txt"))
    assert d["changes"] == [] and len(d["unchanged"]) == 3


def _check(draft, req):
    return {i["id"]: i for i in R.check_draft(req, rd(f"drafts/{draft}"), f"drafts/{draft}", META[draft], P, NOW, CAL)}


def test_problem_draft_flags_all_risks():
    A = R.requirements_from_notice(parse("notices/A_greendata_2026.txt"))
    items = _check("A_draft_v1.txt", A)
    risks = {k for k, v in items.items() if v["status"] == "risk"}
    assert risks == {"doc:개인정보 수집·이용 동의서", "page_limit", "size", "filename", "blind:body", "blind:filename"}
    body = items["blind:body"]
    assert any(e["doc"] == "drafts/A_draft_v1.txt" and e["page"] == 1 and "김하람" in e["quote"] for e in body["evidence"])
    assert items["deadline"]["status"] == "warn" and "학회" in items["deadline"]["detail"]  # 캘린더 충돌 = 개인화


def test_fixed_draft_passes():
    A = R.requirements_from_notice(parse("notices/A_greendata_2026.txt"))
    assert R.summarize(list(_check("A_draft_v2.txt", A).values()))["risk"] == 0


def test_no_false_positive_without_blind_rule():
    old = R.requirements_from_notice(parse("notices/B_nuri_challenge.txt"))
    corr = parse("notices/B_nuri_correction_1.txt")
    B = R.apply_changes(old, corr, R.diff_requirements(old, corr)["changes"])
    items = _check("B_plan_final.txt", B)
    assert "blind:body" not in items  # B 공고에는 블라인드 규정이 없다
    assert items["privacy:body"]["status"] == "pass" and items["form_version"]["status"] == "pass"
    # 정정 전 요구사항(v1)으로 보면 v2 신청서는 위험 → 이전 상태가 아니라 최신 상태로 점검해야 함
    assert _check("B_plan_final.txt", old)["form_version"]["status"] == "risk"


def test_filename_regex():
    rx = R.filename_regex("[누리챌린지]_팀명_개발계획서.pdf")
    assert rx.match("[누리챌린지]_물결_개발계획서.pdf") and not rx.match("누리챌린지_물결_개발계획서.pdf")
    assert not R.filename_regex("팀명_작품명_기획서.pdf").match("김하람_그린데이터_기획서_최종.pdf")


def test_reply_draft_only_when_needed():
    old = R.requirements_from_notice(parse("notices/B_nuri_challenge.txt"))
    corr = parse("notices/B_nuri_correction_1.txt")
    ch = R.diff_requirements(old, corr)["changes"]
    d = R.reply_draft(R.apply_changes(old, corr, ch), ch, P)
    assert d["to"] == "help@nuri-challenge.example" and len(d["body"].splitlines()) <= 6 and d["evidence"]
    assert R.reply_draft(old, [c for c in ch if c["field"] == "deadline"], P) is None
