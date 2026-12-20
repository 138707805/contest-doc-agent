// 브라우저 내 규칙 점검 — agents/rules.py 의 parse_notice / check_draft 를 옮긴 것.
// 서버·API 키 없이 붙여넣은 공고문과 초안을 바로 대조한다.

export type Status = "pass" | "warn" | "risk";
export interface Evidence { doc: string; page: number; line: number; quote: string; terms?: string[] }
export interface Field<T> { value: T; evidence: Evidence }
export interface DocReq { name: string; required: boolean; evidence: Evidence }
export interface Notice {
  title: string; noticeId: string | null; kind: "notice" | "correction" | "reannounce";
  fields: {
    deadline?: Field<string>; page_limit?: Field<{ doc: string; pages: number }>; size_limit_mb?: Field<number>;
    file_format?: Field<string>; filename_rule?: Field<string>; form_version?: Field<string>;
    destination?: Field<{ channel: string; address: string }>;
    blind?: Field<{ forbidden: string[]; filename_too: boolean }>; privacy?: Field<{ forbidden: string[]; filename_too: boolean }>;
  };
  docs: DocReq[];
}
export interface Profile { name: string; affiliation: string; school: string; school_aliases?: string[]; team_name: string }
export interface DraftMeta { filename: string; sizeMb: number; format: string; bundle: string[] }
export interface Item { id: string; label: string; status: Status; detail: string; evidence: Evidence[] }

const PAGE_RE = /^=== (\d+)쪽 ===$/;
const DATE_RE = /(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일(?:\([^)]*\))?\s*(\d{1,2}):(\d{2})/;
const DOC_ITEM_RE = /^(?:-|추가\s*—)\s*(.+?)\s*\[(필수|선택)\]/;
const PLACEHOLDERS = new Set(["팀명", "작품명", "성명", "접수번호"]);
const TERMS = ["성명", "소속", "학교", "연락처"];
const CONTACT_RE = /01\d-?\d{3,4}-?\d{4}|[\w.+-]+@[\w-]+\.[\w.]+/;

export function splitPages(text: string): { page: number; lines: string[] }[] {
  const pages: { page: number; lines: string[] }[] = [];
  let cur: { page: number; lines: string[] } | null = null;
  const lines = text.replace(/\r/g, "").trim().split("\n").map((l) => l.trimEnd());
  for (const raw of lines) {
    const m = raw.trim().match(PAGE_RE);
    if (m) { cur = { page: +m[1], lines: [] }; pages.push(cur); }
    else if (cur) cur.lines.push(raw);
  }
  // 쪽 구분자가 없는 붙여넣기 → 전체를 1쪽으로
  if (!pages.length) return [{ page: 1, lines }];
  return pages;
}

const after = (s: string, key: string) => s.split(key).slice(1).join(key).replace(/^[\s:：]+/, "").trim();
const pad = (n: number) => String(n).padStart(2, "0");

export function parseNotice(text: string, doc = "공고문"): Notice {
  const pages = splitPages(text);
  const title = pages[0]?.lines.find((l) => l.trim())?.trim() ?? "";
  const kind = title.includes("정정") ? "correction" : title.includes("재안내") ? "reannounce" : "notice";
  const n: Notice = { title, noticeId: null, kind, fields: {}, docs: [] };
  const f = n.fields;
  for (const pg of pages) {
    pg.lines.forEach((line, idx) => {
      const s = line.trim();
      const ev: Evidence = { doc, page: pg.page, line: idx + 1, quote: s };
      let m: RegExpMatchArray | null;
      if (!n.noticeId && (m = s.match(/공고번호:\s*([A-Z]+-\d{4}-\d{3})/))) n.noticeId = m[1];
      if (s.includes("변경 전")) return;
      if (s.includes("접수 마감") && (m = s.match(DATE_RE))) {
        const [, y, mo, d, hh, mm] = m.map(Number) as unknown as number[];
        f.deadline = { value: `${y}-${pad(mo)}-${pad(d)}T${pad(hh)}:${pad(mm)}:00+09:00`, evidence: ev };
      } else if (s.startsWith("분량") && (m = s.match(/(\S+?)\s*A4\s*(\d+)\s*(?:쪽|매)\s*이내/))) {
        f.page_limit = { value: { doc: m[1].split(":").pop()!.trim(), pages: +m[2] }, evidence: ev };
      } else if (s.startsWith("파일 용량") && (m = s.match(/(\d+)\s*MB\s*이하/))) {
        f.size_limit_mb = { value: +m[1], evidence: ev };
      } else if (s.startsWith("제출 형식")) {
        f.file_format = { value: after(s, "제출 형식").split(/\s+/)[0], evidence: ev };
      } else if (s.startsWith("파일명 규칙")) {
        f.filename_rule = { value: after(s, "파일명 규칙").split(/\s+/)[0], evidence: ev };
      } else if ((m = s.match(/양식 버전:\s*(v\d+)/))) {
        f.form_version = { value: m[1], evidence: ev };
      } else if (s.startsWith("제출 방법")) {
        const em = s.match(/[\w.+-]+@[\w.-]+/), url = s.match(/https?:\/\/[^\s)]+/);
        f.destination = { value: em ? { channel: "email", address: em[0] } : url ? { channel: "portal", address: url[0] } : { channel: "unknown", address: after(s, "제출 방법") }, evidence: ev };
      } else if (s.startsWith("블라인드 심사") || s.startsWith("개인정보 기재 제한")) {
        const key = s.startsWith("블라인드") ? "blind" : "privacy";
        const body = after(s, key === "blind" ? "블라인드 심사" : "개인정보 기재 제한");
        f[key] = { value: { forbidden: TERMS.filter((t) => body.includes(t)), filename_too: body.includes("파일명") }, evidence: ev };
      }
      if ((m = s.match(DOC_ITEM_RE))) n.docs.push({ name: m[1].trim(), required: m[2] === "필수", evidence: ev });
    });
  }
  return n;
}

export const docKey = (name: string) => name.replace(/\s*\(.*?\)\s*/g, "").trim();

export function filenameRegex(rule: string): RegExp {
  const dot = rule.lastIndexOf(".");
  const stem = rule.slice(0, dot), ext = rule.slice(dot + 1);
  const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp("^" + stem.split("_").map((p) => (PLACEHOLDERS.has(p) ? "[^_]+" : esc(p))).join("_") + "\\." + esc(ext) + "$", "i");
}

function termPatterns(t: string, p: Profile): string[] {
  if (t === "성명") return [p.name];
  if (t === "소속") return [p.affiliation];
  if (t === "학교") return [p.school, ...(p.school_aliases ?? [])];
  return [];
}

export function findPersonalInfo(text: string, doc: string, terms: string[], p: Profile): Evidence[] {
  const hits: Evidence[] = [];
  for (const pg of splitPages(text)) pg.lines.forEach((line, i) => {
    const found = terms.filter((t) => termPatterns(t, p).some((x) => x && line.includes(x)));
    if (terms.includes("연락처") && CONTACT_RE.test(line)) found.push("연락처");
    if (found.length) hits.push({ doc, page: pg.page, line: i + 1, quote: line.trim(), terms: [...new Set(found)].sort() });
  });
  return hits;
}

export function checkDraft(n: Notice, draft: string, meta: DraftMeta, p: Profile, now = new Date()): Item[] {
  const F = n.fields, items: Item[] = [];
  const add = (id: string, label: string, status: Status, detail: string, ev: (Evidence | undefined)[]) =>
    items.push({ id, label, status, detail, evidence: ev.filter(Boolean) as Evidence[] });
  const bundle = new Map(meta.bundle.filter((b) => b.trim()).map((b) => [docKey(b), b]));
  for (const d of n.docs) {
    const k = docKey(d.name);
    if (bundle.has(k)) add(`doc:${k}`, `${d.required ? "필수" : "선택"} 서류 — ${d.name}`, "pass", `첨부됨: ${bundle.get(k)}`, [d.evidence]);
    else if (d.required) add(`doc:${k}`, `필수 서류 — ${d.name}`, "risk", "제출 묶음에 없음 → 누락", [d.evidence]);
    else add(`doc:${k}`, `선택 서류 — ${d.name}`, "pass", "선택 서류(미첨부 가능)", [d.evidence]);
  }
  const pages = splitPages(draft);
  if (F.page_limit) {
    const lim = F.page_limit.value.pages, cnt = pages.length;
    add("page_limit", `분량 — ${F.page_limit.value.doc} ${lim}쪽 이내`, cnt > lim ? "risk" : "pass", `현재 ${cnt}쪽${cnt > lim ? ` → ${cnt - lim}쪽 초과` : ""}`, [F.page_limit.evidence]);
  }
  if (F.size_limit_mb) {
    const lim = F.size_limit_mb.value, mb = meta.sizeMb;
    add("size", `파일 용량 — ${lim}MB 이하`, mb > lim ? "risk" : mb > lim * 0.9 ? "warn" : "pass", `현재 ${mb.toFixed(1)}MB`, [F.size_limit_mb.evidence]);
  }
  if (F.file_format) {
    const ff = F.file_format.value;
    const ok = meta.format.toUpperCase() === ff.toUpperCase() && meta.filename.toLowerCase().endsWith("." + ff.toLowerCase());
    add("format", `제출 형식 — ${ff}`, ok ? "pass" : "risk", `현재 ${meta.format} (${meta.filename})`, [F.file_format.evidence]);
  }
  if (F.filename_rule) {
    const rule = F.filename_rule.value, ok = filenameRegex(rule).test(meta.filename);
    const teamOk = !rule.includes("팀명") || meta.filename.includes(p.team_name);
    add("filename", `파일명 규칙 — ${rule}`, ok && teamOk ? "pass" : !ok ? "risk" : "warn",
      `현재 「${meta.filename}」${ok ? "" : " → 규칙과 형식이 다름"}${teamOk ? "" : ` → 팀명 「${p.team_name}」 없음`}`, [F.filename_rule.evidence]);
  }
  for (const key of ["blind", "privacy"] as const) {
    const rule = F[key];
    if (!rule) continue;
    const terms = rule.value.forbidden, hits = findPersonalInfo(draft, "초안", terms, p);
    const label = key === "blind" ? `블라인드 — 본문에 ${terms.join("·")} 노출 금지` : `개인정보 — 본문에 ${terms.join("·")} 기재 금지`;
    add(`${key}:body`, label, hits.length ? "risk" : "pass",
      hits.length ? `${hits.length}곳에서 발견: ` + hits.slice(0, 6).map((h) => `${h.page}쪽(${h.terms!.join("·")})`).join(", ") : "발견되지 않음",
      [rule.evidence, ...hits.slice(0, 4)]);
    if (key === "blind" && rule.value.filename_too) {
      const fh = terms.filter((t) => termPatterns(t, p).some((x) => x && meta.filename.includes(x)));
      add("blind:filename", `블라인드 — 파일명에 ${terms.join("·")} 노출 금지`, fh.length ? "risk" : "pass",
        fh.length ? `파일명에 ${fh.join("·")} 포함` : "파일명에 개인 식별 정보 없음", [rule.evidence]);
    }
  }
  if (F.form_version) {
    const app = meta.bundle.find((b) => docKey(b) === "참가 신청서");
    const used = app?.match(/v\d+/)?.[0];
    add("form_version", `양식 버전 — ${F.form_version.value}`, used === F.form_version.value ? "pass" : "risk", `첨부 신청서 양식: ${used ?? "확인 불가"}`, [F.form_version.evidence]);
  }
  if (F.destination) {
    const v = F.destination.value;
    add("destination", "제출처 확인", "pass", `${v.channel === "email" ? "이메일" : "누리집 업로드"}: ${v.address}`, [F.destination.evidence]);
  }
  if (F.deadline) {
    const dl = new Date(F.deadline.value), days = Math.floor((dl.getTime() - now.getTime()) / 86400000);
    add("deadline", "마감 여유", days < 0 ? "risk" : days < 3 ? "warn" : "pass", `마감 ${F.deadline.value.slice(0, 16).replace("T", " ")} · ${days < 0 ? "마감 지남" : `D-${days}`}`, [F.deadline.evidence]);
  }
  return items;
}

export function summarize(items: Item[]) {
  const c = { pass: 0, warn: 0, risk: 0 } as Record<Status, number>;
  items.forEach((i) => c[i.status]++);
  return { ...c, verdict: (c.risk ? "risk" : c.warn ? "warn" : "pass") as Status };
}

export const STATUS_KO: Record<Status, string> = { pass: "통과", warn: "주의", risk: "위험" };

export function checklistMarkdown(title: string, items: Item[]): string {
  const s = summarize(items);
  return [`## 제출 전 체크리스트 — ${title}`, `판정: ${STATUS_KO[s.verdict]} (통과 ${s.pass} · 주의 ${s.warn} · 위험 ${s.risk})`, "",
    ...items.flatMap((i) => [`- [${i.status === "pass" ? "x" : " "}] ${STATUS_KO[i.status]} ${i.label} — ${i.detail}`,
      ...i.evidence.slice(0, 2).map((e) => `  - 근거: ${e.doc} ${e.page}쪽 「${e.quote}」`)])].join("\n");
}
