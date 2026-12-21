# 데드라인 키퍼 (Deadline Keeper) — 공모전·제출 서류 관리 개인 비서 (LangChain Deep Agents)

> GitHub: https://github.com/138707805/contest-doc-agent  
> 고정 커밋: `95dd3b0b0420fecc336a4934e5cc9b1e9f0c9fcb` (https://github.com/138707805/contest-doc-agent/tree/95dd3b0b0420fecc336a4934e5cc9b1e9f0c9fcb)  
> 이 ZIP에는 소스 코드(`agents/`, `web/`, `scripts/`, `tests/`, `requirements.txt`)와 실행 데이터(`example/`, `records/`)가 모두 들어 있습니다.

2026 LangChain Personal Agent Hackathon 출품작 · 팀 **이범용**(1인)

공모전·해커톤을 여러 개 동시에 준비하는 1인 참가자를 위해, 공고문·정정 공지·초안이 도착할 때마다
**원문과 이전 상태를 읽고 → 실제로 바뀐 것만 반영하고 → 요구사항과 대조해 → 근거 붙은 결과물을 만들고 →
외부 제출은 사람이 승인한 뒤에만 실행**하는 개인 에이전트입니다. 바뀐 것이 없거나 중복이면 아무것도 하지 않고 이유만 기록합니다.

- 웹앱(배포됨): https://contest-doc-agent.pages.dev — 로그인·결제·API 키 없이 예시 시나리오를 바로 체험 (Cloudflare Pages, Workers AI 「내 문서 점검」 AI 판정 연결 확인)
- 데모 영상: [`docs/demo.mp4`](docs/demo.mp4) (2분 55초, 1920×1080, 한국어 내레이션·자막)
- 설명서: [`docs/description.pdf`](docs/description.pdf)
- 제출용 ZIP: [`submission/contest-doc-agent-submission.zip`](submission/contest-doc-agent-submission.zip)

> **실행 모드 — 실제 LLM 호출**
> 이 저장소의 실행 기록(`records/*.json`)은 **실제 LLM이 판단한 결과**입니다. Google AI Studio(Gemini API 무료 등급)의 OpenAI 호환 엔드포인트
> (`https://generativelanguage.googleapis.com/v1beta/openai/`)로 `gemini-3.5-flash-lite`를 호출해 `deepagents`의 `create_deep_agent` 그래프
> (계획 `write_todos` → 서브에이전트 `task` → 커스텀 도구 → 승인 인터럽트)를 실행했습니다. 8개 사례에서 총 **115회 모델 호출 · 1,009,077 토큰**
> (입력 970,289 / 출력 38,788)을 썼고, 모든 기록에 `"engine": "llm", "llm_called": true`와 호출별 모델명·토큰·응답 시간(`llm_usage`)이 적혀 있습니다.
> 계획·중복 판별·요구사항 추출과 변경 비교·초안 점검·문의 초안·최종 판단은 모델이 내렸고, 일정표·체크리스트 서식과 저장은 결정적 보조 도구가 맡습니다.
> Gemini 3의 함수 호출에 필요한 `thought_signature`(`extra_content`)는 `GeminiChatOpenAI`가 메시지 사이에 보존하고, 무료 등급의 분당 한도(15 RPM)는
> 호출 간격 조절과 429 재시도로 지킵니다. API 키가 없을 때는 같은 그래프가 규칙 정책 모델(`RulePolicyModel`, `--policy`)로 돌아갑니다.

## 제출 자료 목록

| 자료 | 위치 |
|---|---|
| Deep Agents 구현(Python) | [`agents/`](agents) — 오케스트레이터 + 서브에이전트 3종 + 커스텀 도구 12종 + 계획 + 승인 인터럽트 + 실제 LLM 모델 어댑터(`GeminiChatOpenAI`) |
| 웹앱(Vite + React + TS) | [`web/`](web) — 대시보드 · 이벤트 받은함(재생) · 승인 카드 · 내 문서 점검 · 기록/trace(LLM 호출·토큰 표시), Cloudflare Pages 설정 `web/wrangler.toml`, Workers AI 함수 `web/functions/api/judge.ts`, `web/functions/api/v1/chat/completions.ts`(예전 OpenAI 호환 게이트웨이 — 인증 없는 공개 호출로 Workers AI 할당량이 소모될 수 있어 **비활성화(차단)됨**: 모든 요청에 403) |
| 실행 기록 8건 | [`records/`](records) — 행동 3 · 침묵 2(중복·변경 없음) · 거절 1 · 보류 1 · 승인 실행 1, 모두 실제 LLM 실행(`llm_called: true`, `llm_usage` 포함) |
| 예제 데이터(전부 가상) | [`example/`](example) — 공고문 3종(원문 txt+PDF), 정정·재안내·중복 공지, 초안 3종, 사용자 프로필·캘린더, 이벤트 8건 |
| 설명서 PDF | [`docs/description.pdf`](docs/description.pdf) (원본 HTML `docs/description.html`) |
| 데모 영상 | [`docs/demo.mp4`](docs/demo.mp4), 제작 스크립트 `scripts/record_demo.cjs` · `scripts/build_video.py` (내레이션은 자연스러운 한국어 음성 TTS 보이스 `ko-kr-podcaster-9`로 생성) |
| 화면 스크린샷 | [`docs/screens/`](docs/screens) |
| 테스트 | `tests/`(pytest 22건, 실제 LLM 기록 검증 포함), `web/src/lib/*.test.ts`(vitest 13건) |

## 사용 전 / 사용 후

| 상황 | 사용 전 | 데드라인 키퍼 사용 후 |
|---|---|---|
| 새 공고문 | PDF를 열어 마감·서류·분량·파일명 규칙을 손으로 옮겨 적음 | 원문을 읽어 요구사항을 근거(문서·쪽·인용)와 함께 저장, 체크리스트·일정표 생성, 캘린더 충돌 경고 |
| 정정 공지 | 무엇이 바뀌었는지 원공고와 눈으로 비교 | 이전 상태와 비교해 **실제로 바뀐 3건만** 반영, 재안내된 항목은 그대로, 일정표에 변경 전→후 표시, 근거 붙은 문의 초안 |
| 같은 공지 재수신 | 또 읽고 또 헷갈림 | 본문 해시로 중복 판정 → **침묵**, 이유만 기록 |
| 초안 점검 | 제출 직전에야 쪽수 초과·이름 노출 발견 | 필수 서류 누락·쪽수·용량·파일명·블라인드(이름·소속·학교)·양식 버전을 통과/주의/위험으로, 위반 문장 인용과 조치안까지 |
| 제출 | 실수로 미완성본 발송 | 승인 카드에서 **[승인]하기 전에는 전송 도구가 실행되지 않음**, [보류]·[거절] 사유 기록 |

## 실행 방법

### 에이전트(Python 3.11+)
```bash
pip install -r requirements.txt
```
```bash
python -m agents.run --all
```
```bash
python -m agents.run --case c2
```
```bash
python -m agents.run --case c6 --decision approve --reason "직접 승인"
```
```bash
python -m pytest -q
```
- `--all`: c1~c8을 순서대로 처리해 `records/<id>.json`을 쓰고 `web/public/replay/`로 내보냅니다.
- `--case <id>`: 시드 상태에서 그 앞 사례들을 먼저 재생(기록은 쓰지 않음)한 뒤 해당 사례만 기록합니다. 상태는 `runtime/`(git 제외)에 있습니다.
- LLM 모드: `OPENAI_API_KEY`, `OPENAI_BASE_URL`(선택), `OPENAI_MODEL`(선택)을 설정하면 같은 그래프가 `ChatOpenAI`로 실행됩니다. 기록은 이 환경에서 Google AI Studio 무료 Gemini API로 만들었습니다:
  ```bash
  OPENAI_API_KEY="<Gemini API 키>" \
  OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/ \
  OPENAI_MODEL=gemini-3.5-flash-lite \
  python -m agents.run --all
  ```
  제출된 기록의 모델은 `gemini-3.5-flash-lite`(무료 등급 15 RPM·500 RPD)입니다. Gemini 엔드포인트에서는 `GeminiChatOpenAI`가 함수 호출의 `extra_content.google.thought_signature`를 메시지 사이에 보존하고(`GEMINI_RPM`으로 분당 호출 간격 조절, 기본 14 RPM), 역할별 모델은 `OPENAI_MODEL_<역할>`(예: `OPENAI_MODEL_DRAFT_REVIEWER`)로 바꿀 수 있습니다. `--policy`로 규칙 정책을 강제할 수 있습니다.
- LangSmith: `LANGSMITH_API_KEY`(또는 `LANGCHAIN_API_KEY`)가 있으면 `LANGSMITH_TRACING=true`, 프로젝트 `contest-doc-agent`로 자동 활성화됩니다. 키가 없어도 앱 내 trace(`records/*.json`)는 항상 남습니다.

### 웹앱(Node 20+)
```bash
cd web && npm install && npm run build
```
```bash
cd web && npm run preview
```
```bash
cd web && npm test
```
Cloudflare Pages 배포: `web/`를 프로젝트 루트로, 빌드 명령 `npm run build`, 출력 `dist`. `wrangler.toml`의 `[ai] binding = "AI"`가 연결되면
「내 문서 점검」의 AI 판정 버튼이 Workers AI(`@cf/meta/llama-3.3-70b-instruct-fp8-fast` 우선, 무료 모델 폴백 체인)를 부르고, 없으면 안내 문구와 함께 브라우저 규칙 점검 결과만 보여 줍니다.

## 이벤트 사례(로컬 이벤트 재생)

| 사례 | 입력 이벤트 | 최종 판단 | 핵심 |
|---|---|---|---|
| c1 | ① 새 공고문(그린데이터 공모전) | 행동 | 요구사항 8항목·서류 4종 저장, 체크리스트·일정표, 학회 일정 충돌 경고 |
| c2 | ② 정정 공지(누리 챌린지) | 행동 | 마감 연장·양식 v2·시연 영상 추가만 반영, 용량 30MB 재안내는 미반영, 문의 초안 |
| c3 | ③ 같은 정정 공지 전달 메일 | **침묵** | 해시 일치 → 서브에이전트도 부르지 않음 |
| c4 | 재안내(변경 없음) | **침묵** | 분석 결과 실제 변경 0건 |
| c5 | ④ 기획서 초안 v1 | 행동 | 위험 6건(동의서 누락, 12/10쪽, 24.6/20MB, 파일명, 본문·파일명 블라인드 위반) + 조치안 |
| c6 | ⑤ 제출 승인 요청(누리 챌린지, 이메일) | **거절** | 점검 통과였지만 사람이 [거절] → `send_submission` 미실행, 사유 기록 |
| c7 | ⑤ 제출 승인 요청(기획서 v1) | **보류** | 에이전트 권고 "보류" → 사람 [보류] → 그래프는 승인 대기, 미실행 |
| c8 | ⑤ 제출 승인 요청(기획서 v2) | 승인·실행 | [승인] 후에만 실행(데모: `runtime/outbox/` 기록, 실제 전송 없음) |

각 기록에는 입력(이벤트·첨부 앞부분), 읽은 문서, 참조 근거(문서·쪽·줄·인용), 도구 호출(에이전트·인자·결과), Deep Agents 단계
(계획·모델 판단·서브에이전트 위임/결과·도구·승인 요청/결정·최종), 상태 쓰기, 결과물(체크리스트·일정표·문의 초안·조치안),
승인 카드, 실행된 외부 행동, 최종 판단과 이유, 실행 전후 상태, 실행 모드가 들어 있습니다.

## 아키텍처

```
이벤트(example/events/*.json) ──▶ agents.run ──▶ create_deep_agent(오케스트레이터, TodoListMiddleware, HITL interrupt_on)
                                                 │  write_todos(계획)
                                                 │  read_document / read_requirements / read_profile   ← 읽기 도구(원문·이전 상태)
                                                 │  task ─▶ notice-analyst (read_document, read_requirements)
                                                 │       ─▶ draft-reviewer (inspect_attachment, read_document, read_requirements, read_profile)
                                                 │       ─▶ reply-writer   (read_requirements, read_profile)
                                                 │  write_requirements / write_schedule / write_deliverable / write_log  ← 쓰기 도구
                                                 │  send_submission ──▶ [승인 카드: 승인·보류·거절] ──▶ 승인 시에만 실행
                                                 ▼
                    TraceHandler(콜백) ──▶ records/<id>.json ──▶ web/public/replay ──▶ 웹앱(재생·승인 카드·기록 내보내기)
                    (LANGSMITH_API_KEY가 있으면 LangSmith에도 동일 실행 기록)
```

- `agents/graph.py` — 그래프 조립, 모델 선택(OpenAI 호환 LLM ↔ 규칙 정책), Gemini `thought_signature` 보존·호출 간격 조절
- `agents/prompts.py` — 실제 LLM 모드의 오케스트레이터·공고 분석가·초안 검수자·회신 작성자 시스템 프롬프트
- `agents/tools.py` — 커스텀 도구(읽기 4, 쓰기 4, LLM 보조 3 — `write_requirements_from_analysis` 스키마·변경 검증, `build_requirement_checklist`, `format_checklist`, 승인 필요 외부 전송 1). 읽기 도구는 `example/` 밖을 읽지 못함
- `agents/rules.py` — 결정적 규칙 엔진: 공고 파싱(근거 포함), 이전 상태 diff, 초안 점검, 일정·체크리스트·문의 초안 렌더링
- `agents/policy.py` — `RulePolicyModel`: LLM 자리에 꽂는 결정적 채팅 모델. 에이전트별 판단 절차를 제너레이터로 적고, 매 턴 도구 결과를 재생해 다음 도구 호출을 낸다
- `agents/trace.py` — 콜백으로 단계·도구 호출 기록, LangSmith 활성화 경로
- `web/src/lib/rules.ts` — 브라우저용 같은 규칙(파이썬과 같은 판정을 테스트로 확인)

## 범위 — 기존 자산과 새로 구현한 것

- 사용한 기존 자산: LangChain `deepagents`(0.7.53), `langchain`/`langgraph`(HumanInTheLoop 미들웨어, InMemorySaver), React·Vite, Playwright, ffmpeg, 자연스러운 한국어 음성 TTS(영상 내레이션용 보이스 `ko-kr-podcaster-9`, 음성 파일은 저장소에 포함하지 않음).
- 이번에 새로 만든 것: 이 저장소의 모든 코드·예제 데이터·기록·문서(에이전트 구성과 프롬프트, 커스텀 도구, 규칙 엔진, 정책 모델, trace 기록기, 웹앱 5개 화면, Pages Function, 영상·PDF 제작 스크립트, 테스트).

## 알려진 한계

1. **LLM 판단은 단일 무료 모델로 검증**: 기록은 `gemini-3.5-flash-lite` 무료 등급으로 실행해 검증했습니다. 모델이 도구 인자를 먼저 틀리게 내면 스키마 검증 도구(`write_requirements_from_analysis`)가 오류를 돌려주고 분석가를 다시 불러 고치는 자가 교정이 기록에 남아 있습니다(c1·c2). 무료 등급이라 분당 15회 요청 한도가 있어 호출 간격을 두었고, 8건 실행에 약 11분, 1,009,077 토큰을 사용했습니다. 유료 키나 큰 모델이 필요하면 `OPENAI_MODEL`/`OPENAI_MODEL_<역할>`로 바꿀 수 있습니다.
2. **규칙 정책 모드는 보존**: API 키가 없거나 `--policy`를 주면 같은 그래프가 `RulePolicyModel`(결정적 규칙 엔진)로 돌아가 같은 판단을 재현합니다(테스트 `tests/test_agent_cases.py`·브라우저 규칙 점검은 이 모드로 검증). 공고문 파싱 규칙은 `접수 마감:`, `분량:`, `파일명 규칙:` 같은 표현을 찾습니다.
3. **실시간 연동 없음**: 메일·드라이브를 직접 감시하지 않고 로컬 이벤트 파일을 재생합니다. 외부 전송은 실제로 보내지 않고 `runtime/outbox/`에 기록합니다.
4. **PDF 직접 해석 안 함**: 읽기 도구는 PDF와 같은 내용을 쪽 구분자로 저장한 `.txt`를 읽습니다. 첨부 용량은 메타데이터의 시뮬레이션 값입니다.
5. **웹앱은 기록 재생**: 받은함·승인 카드는 `records/`를 재생하며, 승인 카드 버튼은 브라우저 세션 기록만 바꿉니다(그래프 재실행 아님). 「내 문서 점검」만 붙여넣은 텍스트를 실시간으로 점검합니다.
6. **Cloudflare Pages 배포됨**: https://contest-doc-agent.pages.dev — 프로젝트 `contest-doc-agent`, `[ai]` 바인딩 연결과 「AI 판정」 Workers AI 응답을 확인했습니다. (구 모델 `llama-3.1-8b-instruct`가 2026-05-30 폐기되어 2026-12-20에 무료 모델 폴백 체인으로 교체·재배포)
