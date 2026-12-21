"""설명서 PDF(고정 커밋 포함) → submission.json → 제출용 ZIP.

    python scripts/make_submission.py <고정 커밋 해시>
"""
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
commit = sys.argv[1]
pdf = ROOT / "docs" / "description.pdf"
subprocess.run(["node", "scripts/print_pdf.cjs", "docs/description.html", str(pdf), commit], cwd=ROOT, check=True)
def pdf_pages(path: Path) -> int:
    try:
        out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True).stdout
        m = re.search(r"Pages:\s+(\d+)", out)
        if m:
            return int(m.group(1))
    except FileNotFoundError:  # poppler 미설치 환경
        pass
    try:
        import fitz  # PyMuPDF
        with fitz.open(str(path)) as doc:
            return doc.page_count
    except ImportError:
        return len(re.findall(rb"/Type\s*/Page[^s]", path.read_bytes()))


pages = pdf_pages(pdf)
assert 1 <= pages <= 10, f"설명서 {pages}쪽 — 10쪽 이하여야 함"

probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,width,height",
                                   "-of", "json", "docs/demo.mp4"], cwd=ROOT, capture_output=True, text=True).stdout)
dur = float(probe["format"]["duration"])
assert 150 <= dur <= 179, dur

records = sorted((ROOT / "records").glob("*.json"))
recs = [json.loads(p.read_text(encoding="utf-8")) for p in records]
usage = {"calls": sum(r.get("llm_usage", {}).get("calls", 0) for r in recs),
         "prompt_tokens": sum(r.get("llm_usage", {}).get("prompt_tokens", 0) for r in recs),
         "completion_tokens": sum(r.get("llm_usage", {}).get("completion_tokens", 0) for r in recs),
         "total_tokens": sum(r.get("llm_usage", {}).get("total_tokens", 0) for r in recs)}
first_mode = recs[0]["mode"] if recs else {}
if first_mode.get("llm_called"):
    execution_mode = {"engine": first_mode.get("engine", "llm"), "llm_called": True, "model": first_mode.get("model"),
                      "base_url": first_mode.get("base_url"), "calls": usage["calls"], "total_tokens": usage["total_tokens"],
                      "prompt_tokens": usage["prompt_tokens"], "completion_tokens": usage["completion_tokens"],
                      "note": "실제 LLM(Google AI Studio Gemini API 무료 등급, OpenAI 호환 엔드포인트)이 Deep Agents 도구 호출과 판단을 수행. 모든 기록에 llm_called: true 및 llm_usage(호출별 모델명·토큰·응답 시간) 포함. API 키가 없으면 같은 그래프가 규칙 정책 모델(RulePolicyModel)로 돌아감."}
else:
    execution_mode = {"engine": "rule-policy", "llm_called": False,
                      "note": "deepagents 그래프·서브에이전트·도구·승인 인터럽트는 실제 실행, LLM 판단 자리는 결정적 규칙 엔진 정책(모델 호출 없음)."}
sub = {
    "title": "데드라인 키퍼 (Deadline Keeper) — 공모전·제출 서류 관리 개인 비서 (LangChain Deep Agents)",
    "team": {"name": "이범용", "members": 1},
    "competition": "2026 LangChain Personal Agent Hackathon (https://aifactory.space/ko/competitions/9326)",
    "summary": "공모전·해커톤을 여러 개 동시에 준비하는 1인 참가자를 위한 Deep Agents 비서. 공고문·정정 공지·초안·제출 요청이 오면 원문과 이전 상태를 읽고, "
               "실제로 바뀐 것만 반영(중복·변경 없음은 침묵+이유 기록)하며, 요구사항 대조 체크리스트·변경점 일정표·근거 붙은 문의 초안을 만들고, "
               "외부 제출은 승인 카드에서 [승인]한 뒤에만 실행한다.",
    "repository": "https://github.com/138707805/contest-doc-agent",
    "commit": commit,
    "commit_url": f"https://github.com/138707805/contest-doc-agent/tree/{commit}",
    "commit_note": "commit은 코드·데이터·기록·데모 영상·배포 화면이 고정된 커밋. 이 해시를 담는 설명서 PDF·submission.json·제출용 ZIP(소스 포함)은 바로 다음 커밋에서 갱신됨",
    "demo_url": "https://contest-doc-agent.pages.dev",
    "execution_mode": execution_mode,
    "documents": {
        "description_pdf": {"path": "docs/description.pdf", "pages": pages},
        "demo_video": {"path": "docs/demo.mp4", "duration_sec": round(dur, 1), "size_bytes": int(probe["format"]["size"]),
                       "codecs": [s["codec_name"] for s in probe["streams"]], "resolution": "1920x1080",
                       "source": "배포 주소 https://contest-doc-agent.pages.dev 화면을 Playwright로 조작·녹화 (scripts/record_demo.cjs)"},
        "readme": "README.md",
        "example_data": "example/",
        "records": [f"records/{p.name}" for p in records],
    },
}
(ROOT / "submission").mkdir(exist_ok=True)
old = ROOT / "submission" / "submission.json"
# 손으로 덧붙인 키(예: demo_url_verified)는 유지
if old.exists():
    sub = {**json.loads(old.read_text(encoding="utf-8")), **sub}
(ROOT / "submission" / "submission.json").write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

zpath = ROOT / "submission" / "contest-doc-agent-submission.zip"
# ZIP 단독으로도 pip install -r requirements.txt · python -m agents.run --all 이 되도록 소스 전체를 담는다.
# (node_modules·.git·runtime·dist·캐시·ZIP 자신은 제외)
EXCLUDE_DIRS = {".git", "node_modules", "venv", ".venv", "runtime", "__pycache__", ".pytest_cache", "dist", ".wrangler"}
EXCLUDE_FILES = {zpath.resolve(), (ROOT / "web" / "tsconfig.tsbuildinfo").resolve()}
files = []
for f in sorted(ROOT.rglob("*")):
    if not f.is_file():
        continue
    rel = f.relative_to(ROOT)
    if any(part in EXCLUDE_DIRS for part in rel.parts):
        continue
    if f.resolve() in EXCLUDE_FILES or f.suffix == ".pyc":
        continue
    files.append(f)
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        rel = str(f.relative_to(ROOT))
        arc = "submission.json" if rel == "submission/submission.json" else rel
        z.write(f, f"contest-doc-agent-submission/{arc}")
print(f"{zpath.relative_to(ROOT)} · {len(files)} files · {zpath.stat().st_size / 1e6:.1f}MB · PDF {pages}쪽 · 영상 {dur:.1f}s")
