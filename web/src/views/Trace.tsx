import { useState } from "react";
import { AGENT_KO, DECISION, clearLog, download, useLog } from "../lib/data";
import { formatStepSummary } from "../lib/stepSummary";
import type { Index, Rec } from "../types";

export default function Trace({ index, records, sel }: { index: Index; records: Rec[]; sel?: string }) {
  const rec = records.find((r) => r.case_id === sel) ?? records[0];
  const [tab, setTab] = useState<"steps" | "tools" | "evidence" | "json">("steps");
  const log = useLog();
  return (
    <div className="col">
      <div className="card">
        <div className="row between wrap">
          <h2>실행 기록 <small className="muted">records/*.json — 입력·근거·도구 호출·Deep Agents 단계·최종 판단</small></h2>
          <div className="row gap">
            <button className="btn" onClick={() => download(`${rec.case_id}.json`, rec)} data-testid="export-one">이 기록 JSON 내보내기</button>
            <button className="btn primary" onClick={() => download("deadline-keeper-records.json", { exported_at: new Date().toISOString(), mode: index.mode, records, browser_session_log: log })} data-testid="export-all">전체 + 세션 로그 내보내기</button>
          </div>
        </div>
        <div className="tablewrap"><table className="md trace">
          <thead><tr><th>사례</th><th>이벤트</th><th>판단</th><th>도구 호출</th><th>단계</th><th>서브에이전트</th><th>근거</th><th>외부 전송</th><th>모드</th></tr></thead>
          <tbody>{records.map((r) => (
            <tr key={r.case_id} className={r.case_id === rec.case_id ? "on" : ""} onClick={() => (location.hash = `#/trace/${r.case_id}`)}>
              <td className="mono">{r.case_id}</td><td>{r.title}</td>
              <td><span className={`badge ${DECISION[r.final.decision].cls}`}>{DECISION[r.final.decision].ko}</span></td>
              <td>{r.tool_calls.length}</td><td>{r.deep_agents.steps.length}</td>
              <td>{r.deep_agents.subagents_used.map((s) => AGENT_KO[s]).join(", ") || "—"}</td>
              <td>{r.evidence.length}</td><td>{r.executed_external_actions.length}</td>
              <td className="muted">{r.mode.engine}{r.mode.llm_called ? "" : " (LLM 호출 없음)"}</td>
            </tr>))}</tbody>
        </table></div>
      </div>

      <div className="card">
        <div className="row between wrap">
          <h3>{rec.case_id} · {rec.title}</h3>
          <div className="tabs">{(["steps", "tools", "evidence", "json"] as const).map((t) => (
            <button key={t} className={tab === t ? "tab on" : "tab"} onClick={() => setTab(t)}>{{ steps: "단계", tools: "도구 호출", evidence: "근거", json: "원본 JSON" }[t]}</button>))}</div>
        </div>
        <p className="muted">모드: {rec.mode.label} · {rec.mode.framework} · LangSmith: {rec.langsmith.enabled ? `사용(${rec.langsmith.project})` : rec.langsmith.note}</p>
        {rec.llm_usage && rec.llm_usage.calls > 0 && (
          <p className="muted small" data-testid="llm-usage">실제 LLM 호출 {rec.llm_usage.calls}회 · 모델 {rec.llm_usage.models.join(", ")} · 토큰 입력 {rec.llm_usage.prompt_tokens.toLocaleString()} / 출력 {rec.llm_usage.completion_tokens.toLocaleString()} / 합계 {rec.llm_usage.total_tokens.toLocaleString()}</p>
        )}
        {rec.mode.note && <p className="muted small">{rec.mode.note}</p>}
        {tab === "steps" && <div className="tablewrap"><table className="md"><thead><tr><th>#</th><th>ms</th><th>에이전트</th><th>유형</th><th>이름</th><th>내용</th></tr></thead>
          <tbody>{rec.deep_agents.steps.map((s) => <tr key={s.i}><td>{s.i}</td><td>{s.t_ms}</td><td>{AGENT_KO[s.agent] ?? s.agent}</td><td>{s.type}</td><td><code>{s.name}</code></td><td className="clip ssum">{formatStepSummary(s)}</td></tr>)}</tbody></table></div>}
        {tab === "tools" && <div className="tablewrap"><table className="md"><thead><tr><th>에이전트</th><th>도구</th><th>인자</th><th>결과(앞부분)</th></tr></thead>
          <tbody>{rec.tool_calls.map((t, i) => <tr key={i}><td>{AGENT_KO[t.agent] ?? t.agent}</td><td><code>{t.name}</code></td><td className="clip mono">{JSON.stringify(t.args).slice(0, 220)}</td><td className="clip mono">{(t.result_preview ?? t.error ?? "").slice(0, 220)}</td></tr>)}</tbody></table></div>}
        {tab === "evidence" && <ul className="evtable">{rec.evidence.map((e, i) => <li key={i}><span className="mono muted">{e.doc} · {e.page}쪽 {e.line ? `${e.line}행` : ""}</span> 「{e.quote}」 <small className="muted">→ {e.claim}</small></li>)}</ul>}
        {tab === "json" && <pre className="pre">{JSON.stringify(rec, null, 2).slice(0, 20000)}</pre>}
      </div>

      <div className="card">
        <div className="row between"><h3>이 브라우저의 세션 기록 <small className="muted">승인 카드 결정·문서 점검·재생</small></h3>
          <button className="btn small" onClick={clearLog}>지우기</button></div>
        {log.length ? <ul className="evtable">{log.slice().reverse().map((l, i) => (
          <li key={i}><span className="mono muted">{new Date(l.at).toLocaleTimeString("ko-KR")}</span> <b>{l.kind}</b> {l.case ?? ""} {l.decision ? `[${l.decision}]` : ""} {l.reason ?? ""} <span className="muted">{l.detail}</span></li>))}</ul>
          : <p className="muted">아직 없음 — 승인 카드에서 결정하거나 문서 점검을 실행하면 여기에 남습니다.</p>}
      </div>
    </div>
  );
}
