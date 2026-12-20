import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { formatStepSummary, parseLooseJson } from "./stepSummary";
import type { Rec, Step } from "../types";

const rec = (id: string): Rec => JSON.parse(readFileSync(new URL(`../../../records/${id}.json`, import.meta.url), "utf-8"));
const step = (id: string, i: number): Step => rec(id).deep_agents.steps.find((s) => s.i === i)!;

describe("단계 요약 표시 (잘린 JSON summary 정리)", () => {
  it("c5 조치안: kind/title 이 보이고 리터럴 \\n 대신 실제 줄바꿈으로 렌더링", () => {
    const s = step("c5", 20);
    expect(s.summary.startsWith("{")).toBe(true);
    expect(s.summary).toContain("\\n"); // 기록 원문에는 리터럴 \n 이 들어 있다
    const out = formatStepSummary(s);
    expect(out).toContain("[조치안] 조치안");
    expect(out).not.toContain("\\n");
    expect(out).not.toContain('{"kind"');
    expect(out.split("\n").length).toBeGreaterThan(2);
    expect(out).toContain("1. 개인정보 수집·이용 동의서");
  });

  it("c5 체크리스트: 제목과 판정 줄이 보이고 JSON/리터럴 \\n 이 남지 않음", () => {
    const out = formatStepSummary(step("c5", 18));
    expect(out).toContain("[체크리스트] 제출 전 체크리스트 —");
    expect(out).toContain("판정: ⛔ 위험");
    expect(out).not.toContain("\\n");
    expect(out).not.toContain("markdown");
  });

  it("c1 최종 응답: 공고 종류·번호·제목 요약", () => {
    const out = formatStepSummary(step("c1", 17));
    expect(out).toContain("[새 공고] HB-2026-031");
    expect(out).toContain("2026 그린데이터 아이디어 공모전 공고");
    expect(out).not.toContain('"notice_id"');
  });

  it("c2 문의 초안: 받는 사람·제목, 본문 줄바꿈", () => {
    const out = formatStepSummary(step("c2", 37));
    expect(out).toContain("문의 초안 → help@nuri-challenge.example");
    expect(out).toContain("제목: [문의]");
    expect(out).not.toContain("\\n");
    expect(out.split("\n").length).toBeGreaterThanOrEqual(4);
  });

  it("write_log: 결정과 이유만", () => {
    const out = formatStepSummary(step("c5", 28));
    expect(out.startsWith("[행동] ")).toBe(true);
    expect(out).toContain("초안 점검 결과 위험 6건");
    expect(out).not.toContain('"decision"');
  });

  it("인자 없는 도구 호출 {} 와 경로 인자", () => {
    expect(formatStepSummary(step("c5", 12))).toBe("인자 없음");
    expect(formatStepSummary(step("c5", 8))).toBe("drafts/A_draft_v1.txt");
  });

  it("잘린 JSON도 관대한 파서가 앞부분 필드를 읽는다", () => {
    const o = parseLooseJson('{"kind": "checklist", "title": "제목\\n둘째", "markdown": "## 제목\\n판정: 통과…(+123자)');
    expect(o?.kind).toBe("checklist");
    expect(o?.title).toBe("제목\n둘째");
    expect(o?.markdown).toBe("## 제목\n판정: 통과");
  });

  it("일반 텍스트·계획 요약은 그대로 둔다", () => {
    expect(formatStepSummary({ summary: "초안 검수자: 요구사항 대조 점검" })).toBe("초안 검수자: 요구사항 대조 점검");
    expect(formatStepSummary({ summary: "계획 6단계" })).toBe("계획 6단계");
  });
});
