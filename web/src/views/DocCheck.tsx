import { useState } from "react";
import { addLog, loadDoc } from "../lib/data";
import { CopyButton } from "../lib/md";
import { STATUS_KO, checkDraft, checklistMarkdown, parseNotice, summarize, type Item } from "../lib/rules";
import type { Index } from "../types";

const SAMPLES = {
  bad: { notice: "notices/A_greendata_2026.txt", draft: "drafts/A_draft_v1.txt", filename: "김하람_그린데이터_기획서_최종.pdf", size: 24.6, bundle: "참가 신청서(양식 1)\n기획서" },
  good: { notice: "notices/A_greendata_2026.txt", draft: "drafts/A_draft_v2.txt", filename: "물결_빗물지도_기획서.pdf", size: 14.0, bundle: "참가 신청서(양식 1)\n기획서\n개인정보 수집·이용 동의서(양식 2)" },
};

export default function DocCheck({ index }: { index: Index }) {
  const p = index.profile;
  const [notice, setNotice] = useState("");
  const [draft, setDraft] = useState("");
  const [meta, setMeta] = useState({ filename: "", size: 0, format: "PDF", bundle: "" });
  const [prof, setProf] = useState({ name: p.name, affiliation: p.affiliation, school: p.school, team_name: p.team_name, school_aliases: p.school_aliases });
  const [items, setItems] = useState<Item[] | null>(null);
  const [ai, setAi] = useState<{ state: "idle" | "loading" | "ok" | "fallback"; text: string }>({ state: "idle", text: "" });

  const load = async (k: keyof typeof SAMPLES) => {
    const s = SAMPLES[k];
    setNotice(await loadDoc(s.notice)); setDraft(await loadDoc(s.draft));
    setMeta({ filename: s.filename, size: s.size, format: "PDF", bundle: s.bundle });
    setItems(null); setAi({ state: "idle", text: "" });
  };
  const run = () => {
    const n = parseNotice(notice, "공고문");
    const res = checkDraft(n, draft, { filename: meta.filename, sizeMb: +meta.size, format: meta.format, bundle: meta.bundle.split("\n") }, prof);
    setItems(res);
    const s = summarize(res);
    addLog({ kind: "doccheck", decision: s.verdict, detail: `브라우저 규칙 점검: 위험 ${s.risk} · 주의 ${s.warn} · 통과 ${s.pass}` });
  };
  const askAi = async () => {
    setAi({ state: "loading", text: "" });
    try {
      const r = await fetch("./api/judge", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ notice: notice.slice(0, 6000), draft: draft.slice(0, 6000), filename: meta.filename, rule_items: items }) });
      const j = await r.json().catch(() => null);
      if (r.ok && j?.text) setAi({ state: "ok", text: j.text });
      else setAi({ state: "fallback", text: j?.message ?? `Workers AI 함수를 쓸 수 없습니다(HTTP ${r.status}).` });
    } catch {
      setAi({ state: "fallback", text: "이 배포에는 /api/judge(Workers AI 바인딩)가 없습니다." });
    }
  };
  const s = items && summarize(items);
  return (
    <div className="col">
      <div className="card intro">
        <h2>내 문서 점검 <small className="muted">공고문과 초안 텍스트를 붙여넣으면 브라우저 안에서 바로 대조합니다(서버 전송 없음)</small></h2>
        <div className="row gap wrap">
          <button className="btn" onClick={() => load("bad")} data-testid="sample-bad">예시 넣기: 그린데이터 공고 + 문제 초안</button>
          <button className="btn" onClick={() => load("good")}>예시 넣기: 수정본</button>
        </div>
      </div>
      <div className="grid two">
        <label className="card field"><b>공고문 텍스트</b><textarea value={notice} onChange={(e) => setNotice(e.target.value)} placeholder="공고문 본문을 붙여넣으세요. '=== 1쪽 ===' 쪽 구분자가 있으면 쪽 번호로 근거를 보여 줍니다." /></label>
        <label className="card field"><b>초안 텍스트</b><textarea value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="지원서·기획서 초안 본문" /></label>
      </div>
      <div className="grid two">
        <div className="card form">
          <b>제출 파일 정보</b>
          <label>파일명 <input value={meta.filename} onChange={(e) => setMeta({ ...meta, filename: e.target.value })} /></label>
          <label>용량(MB) <input type="number" step="0.1" value={meta.size} onChange={(e) => setMeta({ ...meta, size: +e.target.value })} /></label>
          <label>형식 <input value={meta.format} onChange={(e) => setMeta({ ...meta, format: e.target.value })} /></label>
          <label>함께 낼 서류(줄마다 하나) <textarea rows={3} value={meta.bundle} onChange={(e) => setMeta({ ...meta, bundle: e.target.value })} /></label>
        </div>
        <div className="card form">
          <b>블라인드 점검용 내 정보 <small className="muted">(브라우저에만 있음)</small></b>
          <label>성명 <input value={prof.name} onChange={(e) => setProf({ ...prof, name: e.target.value })} /></label>
          <label>소속 <input value={prof.affiliation} onChange={(e) => setProf({ ...prof, affiliation: e.target.value })} /></label>
          <label>학교 <input value={prof.school} onChange={(e) => setProf({ ...prof, school: e.target.value })} /></label>
          <label>팀명 <input value={prof.team_name} onChange={(e) => setProf({ ...prof, team_name: e.target.value })} /></label>
          <div className="row gap"><button className="btn primary" onClick={run} disabled={!notice || !draft} data-testid="run-check">규칙 점검 실행</button>
            <button className="btn" onClick={askAi} disabled={!items}>AI 판정 요청 (Workers AI)</button></div>
        </div>
      </div>
      {items && s && <div className="card">
        <div className="row between wrap">
          <h3>결과: <span className={`badge big c-${s.verdict}`}>{STATUS_KO[s.verdict]}</span> <small className="muted">통과 {s.pass} · 주의 {s.warn} · 위험 {s.risk}</small></h3>
          <CopyButton text={checklistMarkdown(meta.filename, items)} label="체크리스트 복사" />
        </div>
        <div className="checks">{items.map((i) => (
          <div key={i.id} className={`check c-${i.status}`}>
            <span className={`badge c-${i.status}`}>{STATUS_KO[i.status]}</span>
            <div><b>{i.label}</b> — {i.detail}
              {i.evidence.slice(0, 3).map((e, k) => <div className="md-ev" key={k}>근거: {e.doc} {e.page}쪽 「{e.quote}」</div>)}</div>
          </div>))}</div>
      </div>}
      {ai.state !== "idle" && <div className={`card ${ai.state === "fallback" ? "notice" : ""}`}>
        <h3>AI 판정 {ai.state === "loading" && "…"}</h3>
        {ai.state === "ok" && <pre className="pre">{ai.text}</pre>}
        {ai.state === "fallback" && <p>⚠️ {ai.text} <br /><span className="muted">위의 브라우저 규칙 점검 결과는 그대로 유효합니다. Cloudflare Pages에 [ai] 바인딩(AI)을 연결하면 이 버튼이 Workers AI 의견을 덧붙입니다.</span></p>}
      </div>}
    </div>
  );
}
