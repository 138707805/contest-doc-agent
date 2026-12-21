import { useEffect, useState } from "react";
import type { Index, LogEntry, Rec } from "../types";

const base = "./replay/";
export async function loadAll(): Promise<{ index: Index; records: Rec[] }> {
  const index: Index = await (await fetch(base + "index.json")).json();
  const records = await Promise.all(index.cases.map(async (c) => (await fetch(`${base}${c.id}.json`)).json() as Promise<Rec>));
  return { index, records };
}
const docCache = new Map<string, Promise<string>>();
export function loadDoc(path: string): Promise<string> {
  if (!docCache.has(path)) docCache.set(path, fetch(base + "docs/" + path).then((r) => r.text()));
  return docCache.get(path)!;
}

// 브라우저 세션 기록(승인 카드 결정, 문서 점검 등) — localStorage
const KEY = "deadline-keeper-log";
export function getLog(): LogEntry[] {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; }
}
export function addLog(e: Omit<LogEntry, "at">) {
  const all = [...getLog(), { at: new Date().toISOString(), ...e }];
  localStorage.setItem(KEY, JSON.stringify(all));
  window.dispatchEvent(new Event("deadline-keeper-log"));
}
export function clearLog() { localStorage.removeItem(KEY); window.dispatchEvent(new Event("deadline-keeper-log")); }
export function useLog(): LogEntry[] {
  const [log, setLog] = useState(getLog());
  useEffect(() => {
    const f = () => setLog(getLog());
    window.addEventListener("deadline-keeper-log", f);
    return () => window.removeEventListener("deadline-keeper-log", f);
  }, []);
  return log;
}

export function download(name: string, obj: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const DECISION: Record<string, { ko: string; cls: string; icon: string }> = {
  acted: { ko: "행동", cls: "b-acted", icon: "⚡" },
  silent: { ko: "침묵", cls: "b-silent", icon: "🤫" },
  hold: { ko: "보류", cls: "b-hold", icon: "⏸" },
  rejected: { ko: "거절", cls: "b-reject", icon: "✋" },
  approved_executed: { ko: "승인·실행", cls: "b-approve", icon: "✅" },
  pending: { ko: "대기", cls: "b-hold", icon: "…" },
  unknown: { ko: "?", cls: "b-silent", icon: "?" },
};
export const TYPE_KO: Record<string, string> = { notice_file: "공고 파일", draft_file: "초안 파일", submit_request: "제출 요청" };
export const AGENT_KO: Record<string, string> = { orchestrator: "오케스트레이터", "notice-analyst": "공고 분석가", "draft-reviewer": "초안 검수자", "reply-writer": "회신 초안 작성자" };

export function fmtVal(v: unknown): string {
  if (v === null || v === undefined) return "없음";
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return v.slice(0, 16).replace("T", " ");
  if (typeof v === "object") {
    const o = v as any;
    if ("pages" in o) return `${o.doc} ${o.pages}쪽`;
    if ("address" in o) return o.address;
    if ("forbidden" in o) return o.forbidden.join("·");
    return JSON.stringify(v);
  }
  return String(v);
}
export const fmtTime = (s: string) => s.slice(5, 16).replace("T", " ");
