// 주요 화면 스크린샷: node scripts/screens.cjs [baseUrl] [outDir]
const { chromium } = require("playwright");
const base = process.argv[2] || "http://localhost:4173/";
const out = process.argv[3] || "docs/screens";
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const shot = async (name, hash, act) => {
    await page.goto(base + hash);
    await page.waitForSelector("main .card");
    if (act) await act();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${out}/${name}.png`, fullPage: true });
    console.log("saved", name);
  };
  await shot("01-dashboard", "#/dashboard");
  await shot("02-inbox-correction", "#/inbox/c2");
  await shot("03-inbox-duplicate-silent", "#/inbox/c3");
  await shot("04-inbox-draft-risk", "#/inbox/c5");
  await shot("05-approval-card", "#/approvals/c6", async () => {
    await page.fill('[data-testid="card-c6"] input', "시연 영상 최종본으로 교체 후 다시 요청");
    await page.click('[data-testid="reject-c6"]');
  });
  await shot("06-doc-check", "#/check", async () => {
    await page.click('[data-testid="sample-bad"]'); await page.waitForTimeout(300);
    await page.click('[data-testid="run-check"]');
  });
  await shot("07-trace", "#/trace/c6");
  const m = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true });
  await m.goto(base + "#/dashboard"); await m.waitForSelector("main .card"); await m.waitForTimeout(300);
  await m.screenshot({ path: `${out}/08-mobile-dashboard.png`, fullPage: false });
  console.log("saved mobile");
  await browser.close();
})();
