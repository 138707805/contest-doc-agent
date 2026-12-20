import { useEffect, useMemo, useRef, useState } from "react";
import { AGENT_KO, DECISION, TYPE_KO, addLog, fmtTime, loadDoc } from "../lib/data";
import { CopyButton, Markdown } from "../lib/md";
import { formatStepSummary } from "../lib/stepSummary";
import type { Ev, Index, Rec, Step } from "../types";

const STEP_ICON: Record<string, string> = { plan: "🗒", model: "🧠", tool: "🔧", subagent_start: "🤝", subagent_end: "↩️", final: "🏁", approval_request: "🛂", approval_decision: "👤", tool_error: "⚠️" };
const STEP_KO: Record<string, string> = { plan: "계획", model: "판단", tool: "도구", subagent_start: "서브에이전트 위임", subagent_end: "서브에이전트 결과", final: "최종", approval_request: "승인 요청", approval_decision: "사람의 결정", tool_error: "오류" };
const OUT_KO = { checklist: "✅ 체크리스트", schedule: "📅 일정표", reply_draft: "✉️ 문의 초안", action_plan: "🛠 조치안" } as const;

export default function Inbox({ records, sel }: { index: Index; records: Rec[]; sel?: string }) {
  const rec = records.find((r) => r.case_id === sel) ?? records[0];
  return (
    <div className="grid inbox">
      <aside className="card list">
        <h2>이벤트 받은함 <small className="muted">로컬 이벤트 재생 {records.length}건</small></h2>
        {records.map((r) => {
          const d = DECISION[r.final.decision];
          return (
            <a key={r.case_id} href={`#/inbox/${r.case_id}`} className={`ev ${r.case_id === rec.case_id ? "on" : ""}`}>
              <div className="row between"><span className="mono muted">{r.case_id} · {TYPE_KO[r.input.event.type]}</span><span className={`badge ${d.cls}`}>{d.icon} {d.ko}</span></div>
              <b>{r.title}</b>
              <small className="muted">{fmtTime(r.input.event.received_at)} · {r.input.event.from}</small>
            </a>);
        })}
      </aside>
      <CaseDetail key={rec.case_id} rec={rec} />
    </div>
  );
}

function CaseDetail({ rec }: { rec: Rec }) {
  const steps = rec.deep_agents.steps;
  const [shown, setShown] = useState(steps.length);
  const [playing, setPlaying] = useState(false);
  const [doc, setDoc] = useState<Ev | null>(null);
  const outKeys = (Object.keys(OUT_KO) as (keyof typeof OUT_KO)[]).filter((k) => rec.outputs[k]);
  const [out, setOut] = useState(outKeys[0]);
  const timer = useRef<number>();
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => () => clearInterval(timer.current), []);
  const play = () => {
    clearInterval(timer.current);
    setShown(0); setPlaying(true);
    addLog({ kind: "replay", case: rec.case_id, detail: "타임라인 재생" });
    let n = 0;
    timer.current = window.setInterval(() => {
      n++; setShown(n);
      if (n >= steps.length) { clearInterval(timer.current); setPlaying(false); }
    }, Math.max(90, Math.min(260, 7000 / steps.length)));
  };
  useEffect(() => { if (playing) endRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [shown, playing]);

  const visible = steps.slice(0, shown);
  const lastPlan = [...visible].reverse().find((s) => s.type === "plan")?.todos ?? [];
  const done = shown >= steps.length;
  const d = DECISION[rec.final.decision];
  const ev = rec.input.event;
  return (
    <section className="detail">
      <div className="card">
        <div className="row between wrap">
          <div><div className="eyebrow">{ev.id} · {TYPE_KO[ev.type]} · {fmtTime(ev.received_at)}</div><h2>{rec.title}</h2></div>
          <button className="btn primary" onClick={play} disabled={playing} data-testid="play">{playing ? "재생 중…" : "▶ Deep Agents 처리 재생"}</button>
        </div>
        <div className="meta">
          <span><b>보낸 곳</b> {ev.from}</span><span><b>제목</b> {ev.subject}</span>
          <span><b>첨부</b> <a href="#" onClick={(e) => { e.preventDefault(); setDoc({ doc: ev.attachment, page: 1, quote: "" }); }}>{ev.attachment}</a></span>
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <h3>Deep Agents 단계 <small className="muted">{shown}/{steps.length} · 서브에이전트 {rec.deep_agents.subagents_used.map((s) => AGENT_KO[s]).join(", ") || "없음"}</small></h3>
          <div className="steps">
            {visible.map((s) => <StepRow key={s.i} s={s} />)}
            <div ref={endRef} />
          </div>
        </div>
        <div className="col">
          <div className="card">
            <h3>계획 (write_todos)</h3>
            <ul className="todos">{lastPlan.map((t, i) => <li key={i} className={t.status}>{t.status === "completed" ? "☑" : t.status === "in_progress" ? "▶" : "☐"} {t.content}</li>)}</ul>
          </div>
          <div className="card">
            <h3>참조 근거 <small className="muted">문서·쪽·인용 — 누르면 원문 하이라이트</small></h3>
            <div className="evlist">
              {rec.evidence.slice(0, 14).map((e, i) => (
                <button key={i} className="evq" onClick={() => setDoc(e)}>
                  <span className="mono muted">{e.doc.split("/").pop()} · {e.page}쪽</span>
                  <span>「{e.quote}」</span>
                  {e.claim && <small className="muted">→ {e.claim}</small>}
                </button>))}
              {!rec.evidence.length && <p className="muted">근거 없음</p>}
            </div>
          </div>
        </div>
      </div>

      <div className={`card verdict ${d.cls}`} style={{ opacity: done ? 1 : 0.35 }}>
        <div className="row"><span className={`badge big ${d.cls}`}>{d.icon} {d.ko}</span><b>최종 판단</b></div>
        <p>{rec.final.reason}</p>
        {rec.final.decision === "silent" && <p className="muted">침묵: 저장소·일정표·알림을 바꾸지 않았고, 이유만 기록했습니다.</p>}
        {rec.approval && <p><a className="btn" href={`#/approvals/${rec.case_id}`}>🛂 이 사례의 승인 카드 열기</a></p>}
      </div>

      {outKeys.length > 0 && <div className="card" style={{ opacity: done ? 1 : 0.35 }}>
        <div className="row between wrap">
          <div className="tabs">{outKeys.map((k) => <button key={k} className={k === out ? "tab on" : "tab"} onClick={() => setOut(k)}>{OUT_KO[k]}</button>)}</div>
          {out && <CopyButton text={rec.outputs[out]!.markdown} label="마크다운 복사" />}
        </div>
        {out && <Markdown text={rec.outputs[out]!.markdown} />}
      </div>}
      {doc && <DocViewer ev={doc} onClose={() => setDoc(null)} />}
    </section>
  );
}

function StepRow({ s }: { s: Step }) {
  return (
    <div className={`step st-${s.type} ag-${s.agent}`}>
      <span className="sico">{STEP_ICON[s.type] ?? "•"}</span>
      <div>
        <div className="shead"><span className="agent">{AGENT_KO[s.agent] ?? s.agent}</span> <span className="stype">{STEP_KO[s.type] ?? s.type}</span> <code>{s.name}</code> <span className="muted mono">+{s.t_ms}ms</span></div>
        <div className="ssum">{s.type === "plan" ? (s.todos ?? []).map((t) => `${t.status === "completed" ? "☑" : t.status === "in_progress" ? "▶" : "☐"} ${t.content}`).join("  ") : formatStepSummary(s)}</div>
      </div>
    </div>);
}

export function DocViewer({ ev, onClose }: { ev: Ev; onClose: () => void }) {
  const [text, setText] = useState("");
  useEffect(() => { loadDoc(ev.doc).then(setText); }, [ev.doc]);
  const pages = useMemo(() => {
    const res: { page: number; lines: string[] }[] = [];
    text.split("\n").forEach((l) => {
      const m = l.trim().match(/^=== (\d+)쪽 ===$/);
      if (m) res.push({ page: +m[1], lines: [] }); else res[res.length - 1]?.lines.push(l);
    });
    return res;
  }, [text]);
  const hitRef = useRef<HTMLDivElement>(null);
  useEffect(() => { hitRef.current?.scrollIntoView({ block: "center" }); }, [pages]);
  return (
    <div className="modal" onClick={onClose} role="dialog" aria-label="원문 보기">
      <div className="card docview" onClick={(e) => e.stopPropagation()}>
        <div className="row between"><h3>원문 · {ev.doc}</h3><button className="btn" onClick={onClose}>닫기</button></div>
        {ev.quote && <p className="muted">하이라이트: {ev.page}쪽 「{ev.quote}」</p>}
        <div className="paper">
          {pages.map((p) => (
            <div key={p.page} className="page">
              <div className="pno">{p.page}쪽</div>
              {p.lines.map((l, i) => {
                const hit = ev.quote && p.page === ev.page && l.trim() === ev.quote;
                return <div key={i} ref={hit ? hitRef : undefined} className={hit ? "pl hit" : "pl"}>{l || " "}</div>;
              })}
            </div>))}
        </div>
      </div>
    </div>);
}
