// 데모 영상 녹화: 실제 웹앱(vite preview 또는 배포 URL)을 Playwright로 조작하며 1600x900 녹화(→ build_video.py가 1920x1080로 확대).
//   node scripts/record_demo.cjs <baseUrl> <narration_dir> <out_dir>
// 장면 길이 = 내레이션 길이 + 여유. 장면 시작 시각을 timings.json 으로 남겨 build_video.py 가 음성·자막을 맞춘다.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [base = "http://localhost:4173/", narrDir, outDir] = process.argv.slice(2);
const script = JSON.parse(fs.readFileSync(path.join(__dirname, "demo_script.json"), "utf-8"));
const durs = JSON.parse(fs.readFileSync(path.join(narrDir, "durations.json"), "utf-8"));
const PAD = { title: 2.8, outro: 3.2 };

const CURSOR = `
  addEventListener('DOMContentLoaded', () => {
    const c = document.createElement('div');
    c.id = '__cursor';
    c.style.cssText = 'position:fixed;z-index:99999;width:22px;height:22px;border-radius:50%;background:rgba(47,91,234,.35);border:2px solid #2f5bea;pointer-events:none;left:-50px;top:-50px;transform:translate(-50%,-50%);transition:width .15s,height .15s';
    document.body.appendChild(c);
    addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; });
    addEventListener('mousedown', () => { c.style.width = '34px'; c.style.height = '34px'; });
    addEventListener('mouseup', () => { c.style.width = '22px'; c.style.height = '22px'; });
  });`;

const card = (inner) => `<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>
  body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;font-family:"Noto Sans CJK KR","NanumGothic",sans-serif;
  background:radial-gradient(circle at 20% 20%,#24324d,#101828 60%);color:#fff}
  .w{width:1300px} h1{font-size:84px;margin:0 0 10px;letter-spacing:.02em} h2{font-size:34px;font-weight:500;color:#c7d2fe;margin:0 0 50px}
  .tag{display:inline-block;background:#2f5bea;border-radius:99px;padding:8px 26px;font-size:28px;margin-right:14px}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:26px;margin-top:40px} .it{background:rgba(255,255,255,.08);border-radius:22px;padding:28px 32px;font-size:32px}
  .it b{display:block;font-size:40px;margin-bottom:6px} .muted{color:#a9b4c8;font-size:28px} .big{font-size:36px;line-height:1.5}
  </style></head><body><div class="w">${inner}</div></body></html>`;

const TITLE = card(`<div style="font-size:120px">📁</div><h1>데드라인 키퍼</h1><h2>Deadline Keeper — 공모전·제출 서류 관리 개인 비서 · LangChain Deep Agents</h2>
  <span class="tag">2026 LangChain Personal Agent Hackathon</span><span class="tag" style="background:#15803d">팀 이범용 (1인)</span>
  <p class="muted" style="margin-top:50px">화면의 인물·기관·수치는 모두 가상의 예제 데이터입니다.</p>`);
const PROBLEM = card(`<h2 style="margin-bottom:10px">사용자 — 물리학과 출신 1인 앱 개발자 「김하람」(가상)</h2>
  <div class="big">공모전·해커톤 <b>3건</b>을 동시에 준비 · 목표: 마감 <b>3일 전</b> 완성, 블라인드 감점 <b>0건</b></div>
  <div class="grid">
   <div class="it"><b>📢 정정 공지</b>마감 연장·양식 변경·추가 서류를 놓침</div>
   <div class="it"><b>📨 중복 메일</b>같은 공지가 전달돼 와서 헷갈림</div>
   <div class="it"><b>🙈 블라인드 위반</b>본문·파일명에 이름·소속·학교 노출</div>
   <div class="it"><b>📤 실수 제출</b>확인 없이 보낸 메일은 되돌릴 수 없음</div></div>`);
const OUTRO = card(`<div style="font-size:90px">📁</div><h1 style="font-size:80px">데드라인 키퍼</h1>\n  <p class="muted" style="margin:-30px 0 30px;font-size:34px;letter-spacing:.04em">Deadline Keeper</p>
  <div class="big">✅ 바뀐 것만 반영 &nbsp; 🔎 근거(문서·쪽·인용) &nbsp; 🛂 승인 전 전송 금지 &nbsp; 🧾 전 과정 기록</div>
  <p class="muted" style="margin-top:40px;font-size:30px">github.com/138707805/contest-doc-agent · contest-doc-agent.pages.dev<br>
  기록 실행 모드: Deep Agents + 실제 LLM 판단(도구 호출·토큰 기록 · llm_called: true)</p>
  <span class="tag" style="background:#15803d;margin-top:20px">팀 이범용 (1인)</span>`);

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1, acceptDownloads: true,
    recordVideo: { dir: outDir, size: { width: 1600, height: 900 } } });
  await ctx.addInitScript(CURSOR);
  const page = await ctx.newPage();
  // 녹화는 newPage 때부터 시작되므로, 제목 카드를 먼저 띄워 둔 뒤 t0를 잡는다.
  // newPage 동안의 빈 화면(흰 화면)은 build_video.py가 첫 어두운 프레임 앞을 잘라낸다.
  await page.setContent(TITLE);
  await page.waitForTimeout(250);
  const t0 = Date.now();
  const sleep = (ms) => page.waitForTimeout(ms);
  const go = async (hash) => { await page.goto(base + hash); await page.waitForSelector("main .card"); await sleep(400); };
  const content = (html) => page.setContent(html);
  const click = async (sel) => {
    const el = page.locator(sel).first();
    await el.scrollIntoViewIfNeeded();
    const b = await el.boundingBox();
    await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 18 });
    await sleep(250);
    await page.mouse.down(); await sleep(90); await page.mouse.up();
    await sleep(250);
  };
  const scrollTo = async (sel, block = "start") => {
    await page.locator(sel).first().evaluate((e, b) => e.scrollIntoView({ behavior: "smooth", block: b }), block);
    await sleep(900);
  };
  const type = async (sel, text) => { await click(sel); await page.keyboard.type(text, { delay: 35 }); };

  const ACT = {
    title: async () => { /* t0 전에 이미 표시해 둔 제목 카드 */ },
    problem: async () => content(PROBLEM),
    dashboard: async () => { await go("#/dashboard"); await sleep(2500); await scrollTo(".sched", "center"); await sleep(1200); await click(".timeline-picker button:nth-of-type(1)"); await sleep(1500); await click(".timeline-picker button:nth-of-type(2)"); },
    c1_play: async () => { await go("#/inbox/c1"); await sleep(600); await click('[data-testid="play"]'); },
    c1_out: async () => { await scrollTo(".verdict", "start"); await sleep(2600); await scrollTo(".evlist", "center"); await click(".evq"); await sleep(3000); await click(".docview .btn"); },
    c2_play: async () => { await go("#/inbox/c2"); await sleep(500); await click('[data-testid="play"]'); await sleep(8000); await scrollTo(".md-body", "start"); },
    c2_out: async () => { await click(".tabs .tab:nth-of-type(3)"); await sleep(2800); await go("#/dashboard"); await click(".timeline-picker button:nth-of-type(3)"); await scrollTo(".srow.changed", "center"); },
    c3: async () => { await go("#/inbox/c3"); await sleep(400); await click('[data-testid="play"]'); await sleep(3200); await scrollTo(".verdict", "center"); },
    c4: async () => { await go("#/inbox/c4"); await sleep(300); await click('[data-testid="play"]'); await sleep(2200); await scrollTo(".verdict", "center"); },
    c5_play: async () => { await go("#/inbox/c5"); await sleep(400); await click('[data-testid="play"]'); await sleep(6500); await scrollTo(".md-check.c-risk", "start"); },
    c5_out: async () => { await scrollTo(".evlist", "center"); await click('.evq:has-text("김하람")'); await sleep(2600); await click(".docview .btn"); await click('.tab:has-text("조치안")'); },
    c6: async () => { await go("#/approvals/c6"); await sleep(1200); await type('[data-testid="card-c6"] input', "시연 영상 최종본으로 교체 후 다시 요청"); await click('[data-testid="reject-c6"]'); },
    c7c8: async () => { await scrollTo('[data-testid="card-c7"]', "start"); await type('[data-testid="card-c7"] input', "블라인드 위반 수정 후 재검토"); await click('[data-testid="hold-c7"]'); await scrollTo('[data-testid="card-c8"]', "center"); await click('[data-testid="approve-c8"]'); },
    trace: async () => { await go("#/trace/c6"); await sleep(1500); await click('.tabs .tab:nth-of-type(2)'); await sleep(1500); await click('[data-testid="export-all"]'); },
    check: async () => { await go("#/check"); await sleep(500); await click('[data-testid="sample-bad"]'); await sleep(900); await click('[data-testid="run-check"]'); await scrollTo(".checks", "start"); },
    outro: async () => content(OUTRO),
  };

  const timings = [];
  for (const s of script) {
    const start = (Date.now() - t0) / 1000;
    const dur = durs[s.id] + (PAD[s.id] ?? 1.5);
    const act = ACT[s.id]().catch((e) => console.error("action failed", s.id, e.message));
    await Promise.all([act, sleep(dur * 1000)]);
    const end = (Date.now() - t0) / 1000;
    timings.push({ id: s.id, start, end });
    console.log(s.id, start.toFixed(1), end.toFixed(1));
  }
  const video = page.video();
  await ctx.close();
  await browser.close();
  fs.writeFileSync(path.join(outDir, "timings.json"), JSON.stringify(timings, null, 1));
  fs.renameSync(await video.path(), path.join(outDir, "raw.webm"));
})();
