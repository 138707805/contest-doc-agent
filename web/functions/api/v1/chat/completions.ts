// Cloudflare Pages Function: /api/v1/chat/completions — 비활성화(차단)됨.
// 예전에는 인증 없는 OpenAI 호환 게이트웨이였으나, 외부인이 Workers AI 무료 할당량을 소모할 수 있어
// 모든 메서드에 403을 돌려주도록 막았다. 파일을 지우지 않는 이유: 지우면 SPA 폴백 등으로 경로 응답이 불명확해진다.
// 웹앱의 「AI 판정」은 /api/judge(judge.ts)를 쓰므로 영향이 없다.

export const onRequest = (): Response =>
  new Response(
    JSON.stringify({ error: { message: "This endpoint is disabled.", type: "forbidden", code: "endpoint_disabled" } }),
    { status: 403, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } },
  );
