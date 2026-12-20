// HTML → PDF (A4). {{COMMIT}} 자리에 고정 커밋 해시를 넣는다.
//   node scripts/print_pdf.cjs docs/description.html docs/description.pdf <commit>
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const [src, out, commit = "main"] = process.argv.slice(2);
(async () => {
  const html = fs.readFileSync(src, "utf-8").replaceAll("{{COMMIT}}", commit);
  const tmp = path.join(path.dirname(src), ".print.tmp.html");  // 같은 폴더에 둬야 screens/ 상대경로가 맞는다
  fs.writeFileSync(tmp, html);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto("file://" + path.resolve(tmp), { waitUntil: "networkidle" });
  await page.pdf({ path: out, format: "A4", printBackground: true });
  await browser.close();
  fs.unlinkSync(tmp);
})();
