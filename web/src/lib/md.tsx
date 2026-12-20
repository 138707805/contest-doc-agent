import { Fragment, type ReactNode } from "react";

// 결과물 마크다운(체크리스트·일정표·문의 초안)만 그리는 작은 렌더러
function inline(s: string): ReactNode[] {
  return s.split(/(\*\*[^*]+\*\*|<br>)/g).map((p, i) =>
    p === "<br>" ? <br key={i} /> : p.startsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong> : <Fragment key={i}>{p}</Fragment>);
}

export function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const out: ReactNode[] = [];
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (l.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        if (!/^\|[-| ]+\|$/.test(lines[i])) rows.push(lines[i].slice(1, -1).split("|").map((c) => c.trim()));
        i++;
      }
      i--;
      out.push(<div className="tablewrap" key={i}><table className="md"><thead><tr>{rows[0].map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
        <tbody>{rows.slice(1).map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>)}</tbody></table></div>);
    } else if (l.startsWith("## ")) out.push(<h3 key={i}>{l.slice(3)}</h3>);
    else if (l.startsWith("### ")) out.push(<h4 key={i}>{l.slice(4)}</h4>);
    else if (/^\s+- 근거:/.test(l)) out.push(<div className="md-ev" key={i}>{inline(l.trim().slice(2))}</div>);
    else if (/^- \[[ x]\]/.test(l)) {
      const st = l.includes("위험") ? "risk" : l.includes("주의") ? "warn" : "pass";
      out.push(<div className={`md-check c-${st}`} key={i}>{inline(l.slice(6))}</div>);
    } else if (l.startsWith("- ") || /^\d+\. /.test(l)) out.push(<div className="md-li" key={i}>{inline(l)}</div>);
    else if (l.trim()) out.push(<p key={i}>{inline(l)}</p>);
  }
  return <div className="md-body">{out}</div>;
}

export function CopyButton({ text, label = "복사" }: { text: string; label?: string }) {
  return <button className="btn small" onClick={(e) => {
    navigator.clipboard?.writeText(text);
    const b = e.currentTarget; const t = b.textContent; b.textContent = "복사됨 ✓"; setTimeout(() => (b.textContent = t), 1200);
  }}>{label}</button>;
}
