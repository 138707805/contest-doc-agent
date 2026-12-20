// Cloudflare Pages Function: POST /api/judge
// wrangler.toml 의 [ai] binding = "AI" 가 연결돼 있으면 Workers AI로 '규칙 점검 결과에 대한 2차 의견'을 만든다.
// 바인딩이 없으면 503 + 안내 메시지(화면은 브라우저 규칙 점검 결과만 표시). 키·비밀값은 코드에 없다.
// 모델은 무료 Workers AI 모델을 순서대로 시도하고(폴백 체인), 모두 실패하면 502 + 안내를 돌려준다.

interface AiBinding { run(model: string, input: unknown): Promise<unknown> }
interface Env { AI?: AiBinding }
interface Ctx { request: Request; env: Env }

// 2026-12-20 기준 이 계정에서 동작 확인된 무료 모델. 앞의 모델부터 시도한다.
const MODELS: { id: string; extra?: Record<string, unknown> }[] = [
  { id: "@cf/meta/llama-3.3-70b-instruct-fp8-fast" },
  { id: "@cf/google/gemma-4-26b-a4b-it", extra: { chat_template_kwargs: { enable_thinking: false } } },
  { id: "@cf/openai/gpt-oss-20b" },
  { id: "@cf/qwen/qwen3.8-27b" },
];

const json = (obj: unknown, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json; charset=utf-8" } });

function extractText(out: unknown): string {
  if (!out) return "";
  if (typeof out === "string") return out;
  const o = out as { response?: unknown; choices?: { message?: { content?: unknown } }[]; result?: { response?: unknown } };
  if (typeof o.response === "string") return o.response;
  if (Array.isArray(o.choices) && typeof o.choices[0]?.message?.content === "string") return o.choices[0].message.content as string;
  if (o.result && typeof o.result.response === "string") return o.result.response;
  return "";
}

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
  const attempts: { model: string; error: string }[] = [];
  for (const m of MODELS) {
    try {
      const out = await env.AI.run(m.id, {
        messages: [{ role: "user", content: prompt }],
        max_tokens: 500,
        ...(m.extra ?? {}),
      });
      const text = extractText(out).trim();
      if (!text) { attempts.push({ model: m.id, error: "빈 응답" }); continue; }
      return json({ model: m.id, text, attempts });
    } catch (e) {
      attempts.push({ model: m.id, error: String(e).slice(0, 200) });
    }
  }
  return json({ fallback: true, message: `Workers AI 호출 실패: ${attempts.map((a) => `${a.model}: ${a.error}`).join(" | ").slice(0, 400)}`, attempts }, 502);
};
