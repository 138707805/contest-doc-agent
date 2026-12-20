// Cloudflare Pages Function: POST /api/v1/chat/completions
// OpenAI Chat Completions 호환 게이트웨이 — 이 Pages 프로젝트의 Workers AI 바인딩([ai] binding = "AI")으로
// 실제 모델을 호출해 OpenAI 형식 JSON으로 돌려준다.
//
// 왜 필요한가: Python Deep Agents(agents/graph.py)는 ChatOpenAI로 OpenAI 호환 엔드포인트를 부른다.
// 이 프로젝트의 Workers AI 바인딩은 배포된 Pages Function 안에서만 쓸 수 있으므로(별도 API 토큰 없이),
// OPENAI_BASE_URL=https://contest-doc-agent.pages.dev/api/v1 로 두면 같은 무료 Workers AI 모델을
// Deep Agents 도구 호출(tool calling)에 그대로 쓸 수 있다. OPENAI_API_KEY 값은 아무 문자열이나 괜찮다(검증에 사용 안 함).
//
// 요청은 OpenAI Chat Completions 형식:
//   {model, messages, tools?, tool_choice?, temperature?, max_tokens?}
// 응답도 OpenAI Chat Completions 형식: {id, object, created, model, choices:[{index, message:{role, content, tool_calls?}, finish_reason}], usage}
// 모델마다 돌려주는 tool_calls 모양이 달라서(Llama 3.3: 최상위 tool_calls, gpt-oss-20b: choices[].message.tool_calls) 여기서 하나로 맞춘다.
// 바인딩이 없으면 503, 한도를 넘거나 호출이 실패하면 429/502 OpenAI error 형식을 돌려준다.

interface AiBinding {
  run(model: string, input: unknown): Promise<unknown>;
}
interface Env {
  AI?: AiBinding;
}
interface Ctx {
  request: Request;
  env: Env;
}

// 이 계정에서 동작이 확인된 무료 Workers AI 모델만 허용한다(임의 모델로 과금/오남용 방지).
const ALLOWED_MODELS = new Set<string>([
  "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
  "@cf/meta/llama-4-scout-17b-16e-instruct",
  "@cf/openai/gpt-oss-20b",
  "@cf/google/gemma-4-26b-a4b-it",
  "@cf/qwen/qwen3.8-27b",
  "@cf/mistralai/mistral-small-3.1-24b-instruct",
  "@cf/meta/llama-3.1-8b-instruct",
  "@cf/zai-org/glm-4.7-flash",
  "@cf/moonshotai/kimi-k2.6",
]);

// 모델별 추가 옵션(예: gemma는 thinking을 끄면 JSON을 더 안정적으로 빨리 낸다).
const MODEL_EXTRA: Record<string, Record<string, unknown>> = {
  "@cf/google/gemma-4-26b-a4b-it": { chat_template_kwargs: { enable_thinking: false } },
};

const MAX_BODY_CHARS = 600_000;
const MAX_TOKENS_CAP = 4096;
// Workers AI는 max_tokens를 주지 않으면 256으로 잘라 버려서 추론형 모델이 빈 응답을 내는 일이 잦다.
const DEFAULT_MAX_TOKENS = 2048;

const json = (obj: unknown, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json; charset=utf-8" } });

const oaiError = (message: string, type: string, code: string, status: number) =>
  json({ error: { message, type, code } }, status);

type AnyRec = Record<string, unknown>;

function asString(v: unknown): string {
  if (typeof v === "string") return v;
  if (v == null) return "";
  if (Array.isArray(v)) {
    // 콘텐츠가 [{type:"text", text:"..."}] 배열인 경우
    return v
      .map((p) => (typeof p === "string" ? p : typeof (p as AnyRec)?.text === "string" ? ((p as AnyRec).text as string) : ""))
      .join("");
  }
  try {
    return JSON.stringify(v);
  } catch {
    return String(v);
  }
}

function normArgs(a: unknown): string {
  if (typeof a === "string") {
    const t = a.trim();
    return t ? t : "{}";
  }
  if (a && typeof a === "object") {
    try {
      return JSON.stringify(a);
    } catch {
      return "{}";
    }
  }
  return "{}";
}

// OpenAI tools([{type:"function", function:{name,description,parameters}}]) → Workers AI 전통 함수 호출 형식
// ([{name, description, parameters}]). 들어오는 tools가 이미 평평한 형식이어도 그대로 통과시킨다.
function toWorkersTools(tools: unknown): unknown[] | undefined {
  if (!Array.isArray(tools) || tools.length === 0) return undefined;
  return tools.map((t) => {
    const r = t as AnyRec;
    if (r && typeof r === "object" && "function" in r && r.function && typeof r.function === "object") {
      const f = r.function as AnyRec;
      return { name: f.name, description: f.description ?? "", parameters: f.parameters ?? { type: "object", properties: {} } };
    }
    return t;
  });
}

// 메시지 정리: OpenAI 형식은 그대로 두되, assistant의 tool_calls 인자는 문자열이어야 한다.
function toWorkersMessages(messages: unknown): AnyRec[] {
  if (!Array.isArray(messages)) return [];
  return messages.map((m) => {
    const src = (m ?? {}) as AnyRec;
    // Workers AI는 메시지 content로 문자열만 받는다. LangChain/OpenAI SDK가 보내는
    // [{type:"text", text:"..."}] 형태의 콘텐츠 블록은 문자열로 펼친다.
    const r: AnyRec = { role: String(src.role ?? "user"), content: asString(src.content ?? "") };
    if (typeof src.name === "string" && src.name) r.name = src.name;
    if (src.role === "assistant" && Array.isArray(src.tool_calls)) {
      r.tool_calls = (src.tool_calls as AnyRec[]).map((c, i) => {
        const f = (c.function ?? c) as AnyRec;
        return {
          id: typeof c.id === "string" && c.id ? c.id : `call_${i}`,
          type: "function",
          function: { name: String(f?.name ?? ""), arguments: normArgs(f?.arguments) },
        };
      });
    }
    if (src.role === "tool" && typeof src.tool_call_id === "string") r.tool_call_id = src.tool_call_id;
    return r;
  });
}

interface NormalizedToolCall {
  id: string;
  type: "function";
  function: { name: string; arguments: string };
}

function normToolCalls(raw: unknown): NormalizedToolCall[] {
  if (!Array.isArray(raw)) return [];
  const out: NormalizedToolCall[] = [];
  raw.forEach((c, i) => {
    const r = (c ?? {}) as AnyRec;
    const f = (r.function ?? r) as AnyRec;
    const name = typeof f?.name === "string" ? f.name : typeof r.name === "string" ? r.name : "";
    const args = normArgs(f?.arguments ?? r.arguments ?? r.input ?? {});
    if (!name) return;
    out.push({
      id: typeof r.id === "string" && r.id ? r.id : `call_${i}`,
      type: "function",
      function: { name, arguments: args },
    });
  });
  return out;
}

function usageOf(out: AnyRec): { prompt_tokens: number; completion_tokens: number; total_tokens: number } {
  const u = (out.usage ?? {}) as AnyRec;
  const p = Number(u.prompt_tokens ?? 0) || 0;
  const c = Number(u.completion_tokens ?? 0) || 0;
  const t = Number(u.total_tokens ?? 0) || p + c;
  return { prompt_tokens: p, completion_tokens: c, total_tokens: t };
}

function unwrap(out: unknown): AnyRec {
  let o = (out ?? {}) as AnyRec;
  if (o && typeof o === "object" && "result" in o && o.result && typeof o.result === "object") {
    o = o.result as AnyRec;
  }
  return o;
}

function toOpenAI(out: unknown, model: string, id: string, created: number): AnyRec {
  const o = unwrap(out);
  let content = "";
  let toolCalls: NormalizedToolCall[] = [];
  let finishReason = "stop";

  const choices = o.choices;
  if (Array.isArray(choices) && choices.length > 0) {
    const ch = (choices[0] ?? {}) as AnyRec;
    const msg = (ch.message ?? ch.delta ?? {}) as AnyRec;
    content = asString(msg.content ?? ch.text ?? "");
    toolCalls = normToolCalls(msg.tool_calls ?? ch.tool_calls);
    if (typeof ch.finish_reason === "string" && ch.finish_reason) finishReason = ch.finish_reason;
  }
  if (!content && typeof o.response === "string") content = o.response;
  if (toolCalls.length === 0) {
    toolCalls = normToolCalls(o.tool_calls ?? o.tools);
  }
  if (!content && typeof o.text === "string") content = o.text;
  if (toolCalls.length > 0) finishReason = "tool_calls";

  const message: AnyRec = { role: "assistant", content: content || null };
  if (toolCalls.length > 0) message.tool_calls = toolCalls;
  return {
    id,
    object: "chat.completion",
    created,
    model,
    choices: [{ index: 0, message, finish_reason: finishReason }],
    usage: usageOf(o),
  };
}

function extractError(e: unknown): { message: string; status: number } {
  const raw = e instanceof Error ? e.message : typeof e === "string" ? e : JSON.stringify(e);
  let message = raw || "Workers AI 호출 실패";
  let status = 502;
  try {
    const parsed = JSON.parse(raw) as AnyRec;
    const errs = (parsed?.errors ?? parsed?.error) as unknown;
    if (Array.isArray(errs) && errs[0]) message = String((errs[0] as AnyRec).message ?? message);
    else if (errs && typeof errs === "object" && "message" in (errs as AnyRec)) message = String((errs as AnyRec).message);
  } catch {
    /* raw 문자열 그대로 사용 */
  }
  if (/429|rate limit|neuron|quota|exceeded|capacity/i.test(message)) status = 429;
  return { message: message.slice(0, 500), status };
}

export const onRequestGet = async ({ env }: Ctx): Promise<Response> =>
  json({ ok: true, binding: Boolean(env.AI), object: "gateway", models: [...ALLOWED_MODELS],
         usage: "POST /api/v1/chat/completions (OpenAI Chat Completions 형식)" });

export const onRequestPost = async ({ request, env }: Ctx): Promise<Response> => {
  if (!env.AI) return oaiError("Workers AI 바인딩(AI)이 연결되지 않은 배포입니다.", "server_error", "ai_binding_missing", 503);

  let raw: string;
  try {
    raw = await request.text();
  } catch {
    return oaiError("요청 본문을 읽지 못했습니다.", "invalid_request_error", "bad_body", 400);
  }
  if (raw.length > MAX_BODY_CHARS) return oaiError("요청 본문이 너무 큽니다.", "invalid_request_error", "body_too_large", 413);

  let body: AnyRec;
  try {
    body = JSON.parse(raw) as AnyRec;
  } catch {
    return oaiError("JSON 본문이 필요합니다.", "invalid_request_error", "bad_json", 400);
  }

  const model = String(body.model ?? "").trim();
  if (!ALLOWED_MODELS.has(model)) {
    return oaiError(`허용되지 않은 모델입니다: ${model || "(비어 있음)"}`, "invalid_request_error", "model_not_allowed", 400);
  }
  const messages = toWorkersMessages(body.messages);
  if (messages.length === 0) return oaiError("messages가 필요합니다.", "invalid_request_error", "missing_messages", 400);

  const input: AnyRec = { messages };
  const tools = toWorkersTools(body.tools);
  if (tools) {
    input.tools = tools;
    if (body.tool_choice !== undefined && body.tool_choice !== null) input.tool_choice = body.tool_choice;
  }
  if (typeof body.temperature === "number") input.temperature = Math.max(0, Math.min(2, body.temperature));
  const mt = typeof body.max_tokens === "number" || typeof body.max_completion_tokens === "number"
    ? Number(body.max_tokens ?? body.max_completion_tokens)
    : DEFAULT_MAX_TOKENS;
  input.max_tokens = Math.max(1, Math.min(MAX_TOKENS_CAP, Math.floor(mt)));
  if (typeof body.reasoning_effort === "string") input.reasoning_effort = body.reasoning_effort;
  if (body.response_format && typeof body.response_format === "object") input.response_format = body.response_format;
  if (body.stop !== undefined) input.stop = body.stop;
  Object.assign(input, MODEL_EXTRA[model] ?? {});

  const id = `chatcmpl-${crypto.randomUUID()}`;
  const created = Math.floor(Date.now() / 1000);
  try {
    const out = await env.AI.run(model, input);
    const resp = toOpenAI(out, model, id, created);
    const msg = (resp.choices as AnyRec[])[0].message as AnyRec;
    if (!msg.content && !(Array.isArray(msg.tool_calls) && msg.tool_calls.length)) {
      return oaiError("모델이 빈 응답을 돌려줬습니다.", "server_error", "empty_response", 502);
    }
    return json(resp);
  } catch (e) {
    const { message, status } = extractError(e);
    return oaiError(`Workers AI 호출 실패: ${message}`, status === 429 ? "rate_limit_error" : "server_error",
      status === 429 ? "rate_limit_exceeded" : "ai_call_failed", status);
  }
};
