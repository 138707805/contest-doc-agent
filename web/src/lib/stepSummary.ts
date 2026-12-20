import type { Step } from "../types";

// 단계 요약(summary)은 기록을 아끼려고 300~600자에서 잘리고 "…(+N자)"가 붙는다.
// 그래서 JSON으로 시작하는 요약은 잘려도 읽을 수 있는 관대한 파서로 풀어,
// kind/title 같은 핵심 필드와 요약만 사람이 읽기 좋게 보여 준다.

const KIND_KO: Record<string, string> = {
  checklist: "체크리스트", schedule: "일정표", reply_draft: "문의 초안", action_plan: "조치안",
};
const DECISION_KO: Record<string, string> = {
  acted: "행동", silent: "침묵", hold: "보류", rejected: "거절", approved_executed: "승인·실행",
};

function cleanClipped(s: string): string {
  return s.replace(/…\(\+\d+자\)$/, "");
}

/** JSON.parse가 실패하는 잘린 JSON도 끝까지 읽어 객체로 돌려준다. */
export function parseLooseJson(src: string): Record<string, any> | null {
  let i = 0;
  const n = src.length;
  const ws = () => { while (i < n && /\s/.test(src[i])) i++; };
  const parseString = (): string => {
    i++; // 여는 따옴표
    let out = "";
    while (i < n) {
      const c = src[i++];
      if (c === '"') return out;
      if (c === "\\") {
        if (i >= n) break;
        const e = src[i++];
        if (e === "n") out += "\n";
        else if (e === "t") out += "\t";
        else if (e === "r") out += "\r";
        else if (e === "b") out += "\b";
        else if (e === "f") out += "\f";
        else if (e === "u") {
          const h = src.slice(i, i + 4);
          if (/^[0-9a-fA-F]{4}$/.test(h)) { out += String.fromCharCode(parseInt(h, 16)); i += 4; }
        } else out += e; // \" \\ \/
      } else out += c;
    }
    return cleanClipped(out); // 잘린 문자열 끝의 표식 제거
  };
  const parseValue = (): unknown => {
    ws();
    if (i >= n) return undefined;
    const c = src[i];
    if (c === '"') return parseString();
    if (c === "{") {
      i++;
      const obj: Record<string, unknown> = {};
      while (i < n) {
        ws();
        if (src[i] === "}") { i++; return obj; }
        if (src[i] !== '"') break;
        const k = parseString();
        ws();
        if (src[i] === ":") i++;
        const v = parseValue();
        if (v !== undefined) obj[k] = v;
        ws();
        if (src[i] === ",") { i++; continue; }
        if (src[i] === "}") { i++; return obj; }
        break;
      }
      return obj;
    }
    if (c === "[") {
      i++;
      const arr: unknown[] = [];
      while (i < n) {
        ws();
        if (src[i] === "]") { i++; return arr; }
        const v = parseValue();
        if (v === undefined) break;
        arr.push(v);
        ws();
        if (src[i] === ",") { i++; continue; }
        if (src[i] === "]") { i++; return arr; }
        break;
      }
      return arr;
    }
    const m = /^(?:true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/.exec(src.slice(i));
    if (m) {
      i += m[0].length;
      if (m[0] === "true") return true;
      if (m[0] === "false") return false;
      if (m[0] === "null") return null;
      return Number(m[0]);
    }
    return undefined;
  };
  ws();
  if (src[i] !== "{") return null;
  const v = parseValue();
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, any>) : null;
}

function fmtVal(v: unknown): string {
  if (v === null || v === undefined || v === "") return "없음";
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return v.slice(0, 16).replace("T", " ");
  return String(v);
}

function cleanMarkdown(md: string): string {
  return md
    .replace(/\r/g, "")
    .replace(/\*\*/g, "")
    .replace(/^##\s+/gm, "")
    .replace(/^- \[[ xX]\]\s*(?=[✅⚠️⛔])/gm, "")
    .replace(/^- \[[xX]\]\s*/gm, "☑ ")
    .replace(/^- \[ \]\s*/gm, "☐ ")
    .replace(/^\s{2,}- /gm, "  – ");
}

function clipLines(text: string, maxLines: number): string {
  const lines = text.split("\n").map((l) => l.trimEnd()).filter((l) => l.trim().length > 0);
  const out = lines.slice(0, maxLines);
  if (lines.length > maxLines) out.push("…");
  return out.join("\n");
}

function formatObject(o: Record<string, any>, complete: boolean): string {
  const has = (k: string) => typeof o[k] === "string" && o[k].length > 0;

  // write_deliverable: kind/title + 마크다운 요약(실제 줄바꿈으로)
  // (공고 분석 JSON도 kind·title을 갖으므로 kind_ko가 있으면 분석 결과로 본다)
  if (has("markdown") || (has("kind") && has("title") && !has("kind_ko"))) {
    const kind = KIND_KO[o.kind] ?? (has("kind") ? o.kind : "결과물");
    const title = has("title") ? o.title : "";
    const md = has("markdown") ? cleanMarkdown(o.markdown) : "";
    const lines = md.split("\n").map((l) => l.trimEnd()).filter((l) => l.trim().length > 0);
    if (lines.length && title && lines[0].startsWith(title)) lines.shift();
    const body = lines.length ? clipLines(lines.join("\n"), 5) : "";
    const head = title ? `[${kind}] ${title}` : `[${kind}]`;
    return body ? `${head}\n${body}` : head;
  }

  // write_log: 결정 + 이유
  if (has("decision") && has("reason")) {
    const ko = DECISION_KO[o.decision] ?? o.decision;
    return `[${ko}] ${o.reason}`;
  }

  // reply-writer: 회신 초안
  if (o.reply && typeof o.reply === "object") {
    const r = o.reply as Record<string, any>;
    const lines = [`문의 초안 → ${r.to ?? ""}`, `제목: ${r.subject ?? ""}`];
    if (typeof r.body === "string" && r.body.length) lines.push(clipLines(r.body, 4));
    return lines.join("\n");
  }

  // notice-analyst: 공고 종류·번호·제목 + 잘렸지 않은 경우 변경 건수
  if (has("kind_ko") || (has("notice_id") && o.requirements_after)) {
    const head = [has("kind_ko") ? `[${o.kind_ko}]` : "", o.notice_id ?? ""].filter(Boolean).join(" ");
    const title = o.requirements_after?.title ?? o.requirements_after?.title ?? o.title;
    const lines = [head + (title ? ` — ${title}` : "")];
    const changes = Array.isArray(o.changes) ? o.changes : [];
    if (changes.length) {
      const items = changes.slice(0, 3).map((c: any) => {
        const label = c?.label ?? c?.field ?? "변경";
        const hasOldNew = c && (c.old !== undefined || c.new !== undefined);
        return hasOldNew ? `${label}: ${fmtVal(c.old)} → ${fmtVal(c.new)}` : String(label);
      });
      lines.push(`변경${complete ? ` ${changes.length}건` : ""}: ${items.join(" / ")}${!complete || changes.length > 3 ? " …" : ""}`);
    }
    return lines.join("\n");
  }

  // draft-reviewer / final: 체크리스트 제목 + 파일명
  if (has("title") && (has("filename") || Array.isArray(o.items))) {
    const lines = [o.title];
    if (has("filename") && !o.title.includes(o.filename)) lines.push(`파일명: ${o.filename}`);
    if (complete && Array.isArray(o.items)) {
      const cnt = (st: string) => o.items.filter((it: any) => it?.status === st).length;
      lines.push(`통과 ${cnt("pass")} · 주의 ${cnt("warn")} · 위험 ${cnt("risk")}`);
    }
    return lines.join("\n");
  }

  // write_requirements_from_analysis: 공고 분석 결과 저장
  if (o.analysis && typeof o.analysis === "object") {
    const a = o.analysis as Record<string, any>;
    const head = [has("kind_ko") ? "" : a.kind_ko ? `[${a.kind_ko}]` : "", a.notice_id ?? ""].filter(Boolean).join(" ");
    const lines = [`요구사항 저장 · ${head}${a.title ? ` — ${a.title}` : ""}`];
    if (Array.isArray(a.changes) && a.changes.length) {
      lines.push(`변경 ${a.changes.length}건: ${a.changes.slice(0, 3).map((c: any) => c?.label ?? c?.field ?? "변경").join(" / ")}`);
    }
    return lines.join("\n");
  }

  // write_requirements: 요구사항 저장
  if (o.requirements && typeof o.requirements === "object") {
    const title = o.requirements.title ? ` — ${o.requirements.title}` : "";
    return `요구사항 저장 · ${o.notice_id ?? ""}${title}`;
  }

  // write_schedule: 일정표 갱신
  if (o.status_updates || o.highlight_changes) {
    const lines: string[] = ["일정표 갱신"];
    if (o.status_updates && typeof o.status_updates === "object") {
      for (const [id, st] of Object.entries(o.status_updates)) lines.push(`${id}: ${st}`);
    }
    if (o.highlight_changes && typeof o.highlight_changes === "object") {
      for (const [id, arr] of Object.entries(o.highlight_changes)) {
        if (Array.isArray(arr) && arr.length) {
          lines.push(`${id} 변경: ${arr.map((c: any) => `${c?.label ?? "변경"} ${fmtVal(c?.old)} → ${fmtVal(c?.new)}`).join(", ")}`);
        }
      }
    }
    return lines.join("\n");
  }

  // send_submission: 제출 요청
  if (has("destination") || Array.isArray(o.files)) {
    const files = Array.isArray(o.files) ? o.files.join(", ") : "";
    const lines = [`제출 · ${o.channel ?? ""} ${o.destination ?? ""}`.trim()];
    if (files) lines.push(`파일: ${files}`);
    if (has("summary")) lines.push(o.summary);
    return lines.join("\n");
  }

  // read_document / inspect_attachment: 경로
  if (has("path")) return o.path;

  // read_requirements / read_profile 등 짧은 인자
  if (has("notice_id")) return `공고 ${o.notice_id}`;

  // 그 밖의 객체: 원시 필드만 "키: 값"으로
  const parts: string[] = [];
  for (const [k, v] of Object.entries(o)) {
    if (typeof v === "string") parts.push(`${k}: ${v}`);
    else if (typeof v === "number" || typeof v === "boolean") parts.push(`${k}: ${v}`);
    else if (Array.isArray(v)) parts.push(`${k}: ${v.length}개`);
  }
  return parts.length ? parts.join(" · ") : "인자 없음";
}

/** 단계의 summary를 사람이 읽기 좋은 문자열로 바꾼다(줄바꿈은 실제 개행으로). */
export function formatStepSummary(step: Pick<Step, "summary">): string {
  const raw = step.summary ?? "";
  const trimmed = raw.trim();
  if (!trimmed.startsWith("{")) return raw;
  let complete = false;
  try { JSON.parse(trimmed); complete = true; } catch { /* 잘린 JSON은 관대한 파서로 */ }
  const obj = parseLooseJson(trimmed);
  if (!obj) return raw.replace(/\\n/g, "\n");
  return formatObject(obj, complete);
}
