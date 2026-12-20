import { useState } from "react";
import { DECISION, fmtTime, fmtVal } from "../lib/data";
import type { Change, Index, Rec } from "../types";

export default function Dashboard({ index, records }: { index: Index; records: Rec[] }) {
  const [upto, setUpto] = useState(records.length); // 0 = 처음(이벤트 재생 전)
  const view = upto === 0 ? index.initial : records[upto - 1].state_after;
  const changes = new Map<string, (Change & { case: string })[]>();
  records.slice(0, upto).forEach((r) => (r.outputs.schedule?.rows ?? []).forEach((row) =>
    row.changes.forEach((c) => changes.set(row.notice_id, [...(changes.get(row.notice_id) ?? []), { ...c, case: r.case_id }]))));
  const counts = records.slice(0, upto).reduce<Record<string, number>>((a, r) => ({ ...a, [r.final.decision]: (a[r.final.decision] ?? 0) + 1 }), {});
  const p = index.profile;
  return (
    <div className="grid dash">
      <section className="card profile">
        <div className="eyebrow">사용자 (예제 데이터)</div>
        <h2>{p.name} <small>· 팀 「{p.team_name}」</small></h2>
        <p className="muted">{p.persona}</p>
        <div className="sub">목표</div>
        <ul className="goals">{p.goals.map((g: string) => <li key={g}>{g}</li>)}</ul>
        <div className="sub">선호</div>
        <div className="chips">
          <span className="chip">⏳ 마감 {p.preferences.buffer_days}일 전 완성</span>
          <span className="chip">🙈 블라인드 엄격 점검</span>
          <span className="chip">🔕 바뀐 것만 알림</span>
          <span className="chip">✉️ {p.preferences.reply_tone}</span>
          <span className="chip">🛂 외부 전송은 내 승인 후에만</span>
        </div>
      </section>

      <section className="card stats">
        <div className="eyebrow">처리 현황 ({upto === 0 ? "재생 전" : `${records[upto - 1].case_id}까지`})</div>
        <div className="tiles">
          <div className="tile"><b>{view.schedule.length}</b><span>준비 중인 공모전</span></div>
          <div className="tile"><b>{upto}</b><span>처리한 이벤트</span></div>
          {(["acted", "silent", "hold", "rejected", "approved_executed"] as const).map((d) => (
            <div className={`tile t-${DECISION[d].cls}`} key={d}><b>{counts[d] ?? 0}</b><span>{DECISION[d].icon} {DECISION[d].ko}</span></div>))}
        </div>
      </section>

      <section className="card wide">
        <div className="row between wrap">
          <h2>마감·제출 일정표</h2>
          <div className="timeline-picker" role="group" aria-label="기준 시점">
            <span className="muted">기준 시점</span>
            <button className={upto === 0 ? "chipbtn on" : "chipbtn"} onClick={() => setUpto(0)}>처음</button>
            {records.map((r, i) => <button key={r.case_id} className={upto === i + 1 ? "chipbtn on" : "chipbtn"} onClick={() => setUpto(i + 1)} title={r.title}>{r.case_id}</button>)}
          </div>
        </div>
        <div className="sched">
          {view.schedule.map((row) => {
            const ch = changes.get(row.notice_id) ?? [];
            const dlChange = [...ch].reverse().find((c) => c.label === "접수 마감");
            return (
              <div className={`srow ${ch.length ? "changed" : ""}`} key={row.notice_id}>
                <div className="s-title"><b>{row.title}</b><small className="muted">{row.notice_id}</small></div>
                <div className="s-dl">
                  <span className="lbl">마감</span>
                  {dlChange && <s className="old">{fmtVal(dlChange.old)}</s>}
                  <b className={dlChange ? "new" : ""}>{fmtVal(row.deadline)}</b>
                </div>
                <div className="s-target"><span className="lbl">내 목표일</span>{row.target}{row.conflicts.length > 0 && <div className="warnline">⚠️ 일정 충돌: {row.conflicts.join(", ")}</div>}</div>
                <div className="s-dday"><span className={`dday ${row.d_day <= 7 ? "hot" : ""}`}>D-{row.d_day}</span></div>
                <div className="s-status"><span className={`badge ${statusCls(row.status)}`}>{row.status}</span></div>
                {ch.length > 0 && <div className="s-changes">{ch.map((c, i) => (
                  <span className="change" key={i}><a href={`#/inbox/${c.case}`} className="ctag">{c.case}</a> <b>{c.label}</b> {c.old !== null && <><s>{fmtVal(c.old)}</s> → </>}<mark>{fmtVal(c.new)}</mark></span>))}</div>}
              </div>);
          })}
        </div>
      </section>

      <section className="card wide">
        <h2>최근 판단</h2>
        <div className="recent">
          {records.slice(0, upto).reverse().map((r) => (
            <a className="recent-item" href={`#/inbox/${r.case_id}`} key={r.case_id}>
              <span className={`badge ${DECISION[r.final.decision].cls}`}>{DECISION[r.final.decision].icon} {DECISION[r.final.decision].ko}</span>
              <span className="muted mono">{r.case_id} · {fmtTime(r.input.event.received_at)}</span>
              <b>{r.title}</b>
              <span className="muted reason">{r.final.reason}</span>
            </a>))}
          {upto === 0 && <p className="muted">아직 재생한 이벤트가 없습니다. 기준 시점을 옮기거나 이벤트 받은함에서 재생해 보세요.</p>}
        </div>
      </section>
    </div>
  );
}

export function statusCls(s: string) {
  if (s.includes("완료")) return "b-approve";
  if (s.includes("거절")) return "b-reject";
  if (s.includes("위험")) return "b-risk";
  if (s.includes("정정") || s.includes("신규")) return "b-acted";
  return "b-silent";
}
