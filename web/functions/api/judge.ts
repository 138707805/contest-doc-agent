// Cloudflare Pages Function: POST /api/judge
// wrangler.toml 의 [ai] binding = "AI" 가 연결돼 있으면 Workers AI로 '규칙 점검 결과에 대한 2차 의견'을 만든다.
// 바인딩이 없으면 503 + 안내 메시지(화면은 브라우저 규칙 점검 결과만 표시). 키·비밀값은 코드에 없다.

interface AiBinding { run(model: string, input: unknown): Promise<{ response?: string }> }
interface Env { AI?: AiBinding }
interface Ctx { request: Request; env: Env }

const MODEL = "@cf/meta/llama-3.1-8b-instruct";
const json = (obj: unknown, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json; charset=utf-8" } });

export const onRequestPost = async ({ request, env }: Ctx): Promise<Response> => {
  if (!env.AI) return json({ fallback: true, message: "Workers AI 바인딩(AI)이 연결되지 않은 배포입니다." }, 503);
  let body: { notice?: string; draft?: string; filename?: string; rule_items?: unknown };
  try { body = await request.json(); } catch { return json({ error: "JSON 본문이 필요합니다." }, 400); }
  const notice = String(body.notice ?? "").slice(0, 6000), draft = String(body.draft ?? "").slice(0, 6000);
  if (!notice || !draft) return json({ error: "notice와 draft가 필요합니다." }, 400);
  const prompt = [
    "너는 공모전 제출 서류 검수자다. 아래 공고문과 초안을 대조해 규칙 점검이 놓쳤을 수 있는 위험을 한국어로 5줄 이내로 지적하라.",
    "각 줄은 '[위험|주의] 내용 — 근거: 공고문 인용'. 근거가 없으면 쓰지 마라.",
    `규칙 점검 결과: ${JSON.stringify(body.rule_items ?? []).slice(0, 2500)}`,
    `파일명: ${String(body.filename ?? "")}`, `=== 공고문 ===\n${notice}`, `=== 초안 ===\n${draft}`,
  ].join("\n");
  try {
    const out = await env.AI.run(MODEL, { messages: [{ role: "user", content: prompt }], max_tokens: 500 });
    return json({ model: MODEL, text: out.response ?? "" });
  } catch (e) {
    return json({ fallback: true, message: `Workers AI 호출 실패: ${String(e).slice(0, 200)}` }, 502);
  }
};
