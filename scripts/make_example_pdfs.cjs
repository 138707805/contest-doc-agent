// example/ 의 공고문·초안 원문 텍스트(.txt)를 PDF로 인쇄한다. '=== N쪽 ===' 하나가 PDF 한 쪽.
//   node scripts/make_example_pdfs.cjs
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "example");
const esc = (s) => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  for (const dir of ["notices", "drafts"]) {
    for (const f of fs.readdirSync(path.join(root, dir)).filter((x) => x.endsWith(".txt"))) {
      const text = fs.readFileSync(path.join(root, dir, f), "utf-8");
      const pages = text.split(/^=== \d+쪽 ===$/m).slice(1);
      const html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>
        @page{size:A4;margin:22mm 20mm} body{font-family:"Noto Sans CJK KR","NanumGothic",sans-serif;font-size:11.5pt;line-height:1.75;color:#111}
        .p{page-break-after:always;white-space:pre-wrap;position:relative;min-height:240mm} .p:last-child{page-break-after:auto}
        .p:first-child .l1{font-size:17pt;font-weight:700} .no{position:absolute;bottom:0;width:100%;text-align:center;color:#888;font-size:9pt}
        .wm{color:#b00;font-size:8.5pt;border:1px solid #b00;display:inline-block;padding:1px 6px;margin-bottom:8px}</style></head><body>
        ${pages.map((p, i) => `<div class="p"><div class="wm">가상 예제 문서 · ${esc(dir)}/${esc(f)}</div>${p.trim().split("\n").map((l, j) => `<div class="${i === 0 && j === 0 ? "l1" : ""}">${esc(l) || "&nbsp;"}</div>`).join("")}<div class="no">- ${i + 1} -</div></div>`).join("")}</body></html>`;
      await page.setContent(html);
      await page.pdf({ path: path.join(root, dir, f.replace(/\.txt$/, ".pdf")), format: "A4", printBackground: true });
      console.log(dir, f, pages.length, "pages");
    }
  }
  await browser.close();
})();
