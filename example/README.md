# 예제 데이터 (전부 가상)

인물·기관·공고번호·수치·URL(`*.example*`)은 모두 해커톤 시연용으로 지어낸 것입니다.

| 경로 | 내용 |
|---|---|
| `profile.json` | 예제 사용자(물리학과 출신 1인 앱 개발자): 목표·선호(마감 3일 전 완성, 블라인드 엄격 점검, 바뀐 것만 알림, 회신 말투, 외부 전송은 승인 후) |
| `calendar.json` | 사용자 캘린더(마감 직전 일정 충돌 판단에 사용) |
| `notices/*.txt` · `*.pdf` | 공고문 원문. `.txt`는 읽기 도구가 읽는 원문 텍스트, `.pdf`는 같은 내용을 쪽 단위로 인쇄한 문서(`=== N쪽 ===` 하나 = PDF 한 쪽) |
| `notices/A_greendata_2026` | 새 공고(그린데이터 아이디어 공모전, 블라인드 심사) |
| `notices/B_nuri_challenge` · `B_nuri_correction_1` | 누리 앱 개발 챌린지 원공고 + 정정 공지(마감 연장·양식 v2·시연 영상 추가, 용량은 재안내) |
| `notices/FW_B_nuri_correction_1` | 같은 정정 공지가 전달 메일로 다시 온 것(공백·줄바꿈만 다름 → 중복) |
| `notices/C_starlight_film` · `C_starlight_reannounce` | 별빛 과학 영상 공모전 + 변경 없는 재안내 |
| `drafts/A_draft_v1` | 문제 있는 기획서 초안(12쪽, 이름·소속·학교 노출) |
| `drafts/A_draft_v2` | 수정본(10쪽, 익명화) |
| `drafts/B_plan_final` | 누리 챌린지 개발계획서(통과) |
| `drafts/attachments.json` | 첨부 수신 메타데이터(원래 파일명·용량·함께 낸 서류 묶음). **용량은 시뮬레이션 값**이다(이미지가 든 원본 PDF를 가정; 저장소의 텍스트 PDF는 훨씬 작다) |
| `events/c1~c8.json` | 로컬 재생용 이벤트 8건. `expected.outcome`은 테스트가 검증하는 기대 결과, `simulated_human_decision`은 승인 카드에서 사람이 내린 결정(데모용) |
| `state/store_seed.json` | 재생 전 이전 상태(이미 처리해 둔 B·C 공고). `python -m agents.run --rebuild-seed`로 원문에서 다시 만든다 |
