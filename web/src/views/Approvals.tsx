import { useState } from "react";
import { DECISION, addLog, useLog } from "../lib/data";
import { Markdown } from "../lib/md";
import type { Index, Rec } from "../types";

type Choice = "approve" | "hold" | "reject";
const KO: Record<Choice, string> = { approve: "승인", hold: "보류", reject: "거절" };

export default function Approvals({ records, sel }: { index: Index; records: Rec[]; sel?: string }) {
  const cards = records.filter((r) => r.approval);
  return (
    <div className="col">
      <div className="card intro">
        <h2>승인 카드 <small className="muted">외부로 나가는 행동(제출 메일·포털 업로드)은 [승인] 전에는 절대 실행되지 않습니다</small></h2>
        <p className="muted">에이전트가 <code>send_submission</code>을 호출하면 LangChain HumanInTheLoop 인터럽트로 그래프가 멈추고 이 카드가 뜹니다.
          아래 버튼을 눌러 직접 결정해 보세요. 결과는 이 브라우저의 기록(기록·trace 탭)에 남고, 실제 전송은 일어나지 않습니다(데모: outbox 기록).</p>
      </div>
      {cards.map((r) => <Card key={r.case_id} rec={r} focus={r.case_id === sel} />)}
    </div>
  );
}

function Card({ rec, focus }: { rec: Rec; focus: boolean }) {
  const a = rec.approval!;
  const log = useLog().filter((l) => l.kind === "approval" && l.case === rec.case_id);
  const last = log[log.length - 1];
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  const risky = a.args.summary.includes("보류");
  const decide = (c: Choice) => {
    if (c !== "approve" && !reason.trim()) { setErr(`[${KO[c]}] 사유를 적어 주세요 — 사유도 기록에 남습니다.`); return; }
    setErr("");
    addLog({ kind: "approval", case: rec.case_id, decision: c, reason: reason.trim() || "승인", detail: c === "approve" ? "send_submission 실행(데모: outbox 기록, 실제 전송 없음)" : "send_submission 미실행" });
    setReason("");
  };
  const rd = DECISION[rec.final.decision];
  return (
    <section className={`card approval ${focus ? "focus" : ""} ${risky ? "risky" : ""}`} id={rec.case_id} data-testid={`card-${rec.case_id}`}>
      <div className="row between wrap">
        <div><div className="eyebrow">{rec.case_id} · 승인 필요 · 도구 <code>{a.tool}</code></div><h3>{rec.title}</h3></div>
        <span className={`badge ${risky ? "b-risk" : "b-approve"}`}>{risky ? "⛔ 권고: 보류" : "✅ 권고: 제출 가능"}</span>
      </div>
      <dl className="kv">
        <dt>채널</dt><dd>{a.args.channel === "email" ? "📧 이메일 발송" : "🌐 포털 업로드"}</dd>
        <dt>받는 곳</dt><dd className="mono">{a.args.destination}</dd>
        <dt>파일</dt><dd className="mono">{a.args.files.join(", ")}</dd>
        <dt>에이전트 요약</dt><dd>{a.args.summary}</dd>
      </dl>
      <button className="btn small" onClick={() => setOpen(!open)}>{open ? "체크리스트 접기" : "제출 전 체크리스트 펼치기"}</button>
      {open && rec.outputs.checklist && <Markdown text={rec.outputs.checklist.markdown} />}
      <div className="decide">
        <input placeholder="보류·거절 사유 (승인은 비워도 됨)" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="결정 사유" />
        <div className="row gap">
          <button className="btn approve" onClick={() => decide("approve")} data-testid={`approve-${rec.case_id}`}>승인</button>
          <button className="btn hold" onClick={() => decide("hold")} data-testid={`hold-${rec.case_id}`}>보류</button>
          <button className="btn reject" onClick={() => decide("reject")} data-testid={`reject-${rec.case_id}`}>거절</button>
        </div>
        {err && <div className="errline">{err}</div>}
      </div>
      {last && <div className={`result r-${last.decision}`} data-testid={`result-${rec.case_id}`}>
        <b>내 결정: [{KO[last.decision as Choice]}]</b> {last.decision === "approve"
          ? "→ send_submission 실행됨 · (데모) runtime/outbox 기록과 같은 결과, 실제 메일·업로드는 없음"
          : last.decision === "hold" ? "→ 실행 안 됨 · 그래프는 승인 대기 상태로 유지" : "→ 실행 안 됨 · 에이전트가 거절 사유를 기록하고 재시도하지 않음"}
        <div className="muted">사유: {last.reason} · {new Date(last.at).toLocaleString("ko-KR")}</div>
      </div>}
      <div className="recorded">
        <span className="muted">기록된 실행(records/{rec.case_id}.json):</span> 사람의 결정 [{KO[a.decision as Choice]}] — {a.reason}
        <span className={`badge ${rd.cls}`}>{rd.icon} {rd.ko}</span>
        <span className="muted"> · 외부 전송 실행 {rec.executed_external_actions.length}건</span>
      </div>
    </section>);
}
