import { useEffect, useState } from "react";
import { loadAll } from "./lib/data";
import type { Index, Rec } from "./types";
import Dashboard from "./views/Dashboard";
import Inbox from "./views/Inbox";
import Approvals from "./views/Approvals";
import DocCheck from "./views/DocCheck";
import Trace from "./views/Trace";

const TABS = [
  ["dashboard", "📅 대시보드"],
  ["inbox", "📥 이벤트 받은함"],
  ["approvals", "🛂 승인 카드"],
  ["check", "🔍 내 문서 점검"],
  ["trace", "🧾 기록·trace"],
] as const;

function useHash() {
  const [h, setH] = useState(location.hash.slice(2) || "dashboard");
  useEffect(() => {
    const f = () => { setH(location.hash.slice(2) || "dashboard"); window.scrollTo(0, 0); };
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  return h;
}

export default function App() {
  const [data, setData] = useState<{ index: Index; records: Rec[] } | null>(null);
  const [err, setErr] = useState("");
  const hash = useHash();
  const [tab, arg] = hash.split("/");
  useEffect(() => { loadAll().then(setData).catch((e) => setErr(String(e))); }, []);
  return (
    <div className="app">
      <header className="top">
        <a className="brand" href="#/dashboard"><span className="logo">📁</span><span><b>데드라인 키퍼</b><small>Deadline Keeper · 공모전 제출 서류 비서 · LangChain Deep Agents</small></span></a>
        <nav>{TABS.map(([k, label]) => <a key={k} href={`#/${k}`} className={tab === k ? "on" : ""}>{label}</a>)}</nav>
      </header>
      {data && <div className="modebar">
        <span className="pill">실행 모드</span> {data.index.mode.label}
        <span className="muted"> · 기록은 <code>python -m agents.run --all</code> 결과를 그대로 재생 · 로그인·API 키 불필요 · 모든 인물·기관은 가상</span>
      </div>}
      <main>
        {err && <div className="card error">데이터를 불러오지 못했습니다: {err}</div>}
        {!data && !err && <div className="card">불러오는 중…</div>}
        {data && tab === "dashboard" && <Dashboard {...data} />}
        {data && tab === "inbox" && <Inbox {...data} sel={arg} />}
        {data && tab === "approvals" && <Approvals {...data} sel={arg} />}
        {data && tab === "check" && <DocCheck index={data.index} />}
        {data && tab === "trace" && <Trace {...data} sel={arg} />}
      </main>
      <footer>데드라인 키퍼 (Deadline Keeper) · 2026 LangChain Personal Agent Hackathon 출품작 · 팀 이범용(1인) · <a href="https://github.com/138707805/contest-doc-agent">GitHub</a></footer>
    </div>
  );
}
