import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { checkDraft, filenameRegex, parseNotice, summarize } from "./rules";

const ex = (p: string) => readFileSync(new URL(`../../../example/${p}`, import.meta.url), "utf-8");
const profile = JSON.parse(ex("profile.json"));
const attach = JSON.parse(ex("drafts/attachments.json"));
const meta = (k: string) => ({ filename: attach[k].original_filename, sizeMb: attach[k].size_bytes / 1048576, format: attach[k].format, bundle: attach[k].bundle });
const NOW = new Date("2026-12-20T21:30:00+09:00");

describe("브라우저 규칙 점검 (agents/rules.py 와 같은 판정)", () => {
  const A = parseNotice(ex("notices/A_greendata_2026.txt"), "A");

  it("공고문 필드를 근거와 함께 추출", () => {
    expect(A.noticeId).toBe("HB-2026-031");
    expect(A.fields.deadline?.value).toBe("2027-01-15T18:00:00+09:00");
    expect(A.fields.page_limit?.value).toEqual({ doc: "기획서", pages: 10 });
    expect(A.fields.blind?.value).toEqual({ forbidden: ["성명", "소속", "학교"], filename_too: true });
    expect(A.docs.map((d) => d.required)).toEqual([true, true, true, false]);
  });

  it("문제 초안: 파이썬 규칙 엔진과 같은 위험 6건", () => {
    const items = checkDraft(A, ex("drafts/A_draft_v1.txt"), meta("A_draft_v1.txt"), profile, NOW);
    const risks = items.filter((i) => i.status === "risk").map((i) => i.id).sort();
    expect(risks).toEqual(["blind:body", "blind:filename", "doc:개인정보 수집·이용 동의서", "filename", "page_limit", "size"].sort());
    expect(items.find((i) => i.id === "blind:body")!.evidence.some((e) => e.page === 1 && e.quote.includes("김하람"))).toBe(true);
  });

  it("수정본은 위험 0건", () => {
    expect(summarize(checkDraft(A, ex("drafts/A_draft_v2.txt"), meta("A_draft_v2.txt"), profile, NOW)).risk).toBe(0);
  });

  it("정정 공지에서 '변경 전' 줄은 새 값으로 읽지 않음", () => {
    const c = parseNotice(ex("notices/B_nuri_correction_1.txt"), "B정정");
    expect(c.kind).toBe("correction");
    expect(c.fields.deadline?.value).toBe("2027-01-04T23:59:00+09:00");
    expect(c.docs.map((d) => d.name)).toEqual(["시연 영상 링크(3분 이내)"]);
  });

  it("파일명 규칙 정규식", () => {
    expect(filenameRegex("[누리챌린지]_팀명_개발계획서.pdf").test("[누리챌린지]_물결_개발계획서.pdf")).toBe(true);
    expect(filenameRegex("팀명_작품명_기획서.pdf").test("김하람_그린데이터_기획서_최종.pdf")).toBe(false);
  });
});
