"""경로 · 상태 저장소 · 실행 중 기록(RunContext)."""
from __future__ import annotations

import contextvars
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import rules

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "example"
RECORDS = ROOT / "records"
RUNTIME = ROOT / "runtime"  # 실행 중 바뀌는 상태(.gitignore). 매 실행마다 시드에서 재구성
SEED = EXAMPLE / "state" / "store_seed.json"
SEED_SOURCES = [  # 이벤트 재생 이전에 이미 처리해 둔 공고(= 이전 상태)
    ("notices/B_nuri_challenge.txt", "2026-12-01T19:00:00+09:00"),
    ("notices/C_starlight_film.txt", "2026-12-10T20:00:00+09:00"),
]


def load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def dump_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def safe_example_path(rel: str) -> Path:
    """읽기 도구는 example/ 안의 파일만 읽는다(경로 탈출 차단)."""
    p = (EXAMPLE / rel).resolve()
    if EXAMPLE.resolve() not in p.parents or not p.is_file():
        raise ValueError(f"example/ 안의 파일이 아닙니다: {rel}")
    return p


def build_seed() -> dict:
    store = {"contests": {}, "processed": [], "status": {}}
    for rel, at in SEED_SOURCES:
        parsed = rules.parse_notice(safe_example_path(rel).read_text(encoding="utf-8"), rel)
        store["contests"][parsed["notice_id"]] = rules.requirements_from_notice(parsed)
        store["processed"].append({"hash": parsed["hash"], "doc": rel, "notice_id": parsed["notice_id"], "at": at})
        store["status"][parsed["notice_id"]] = "준비 중"
    return store


def reset_runtime() -> None:
    shutil.rmtree(RUNTIME, ignore_errors=True)
    (RUNTIME / "outbox").mkdir(parents=True)
    dump_json(RUNTIME / "store.json", load_json(SEED))


def load_store() -> dict:
    return load_json(RUNTIME / "store.json")


def save_store(store: dict) -> None:
    dump_json(RUNTIME / "store.json", store)


@dataclass
class RunContext:
    """한 이벤트 처리 동안 도구·콜백이 함께 쓰는 기록 버퍼."""
    event: dict
    t0: float = field(default_factory=time.monotonic)
    steps: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    docs_read: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    deliverables: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    state_writes: list = field(default_factory=list)
    approval: dict | None = None
    executed: list = field(default_factory=list)
    llm_calls: list = field(default_factory=list)  # LLM 모드에서 실제 모델 호출별 사용량·응답 추적
    agent_stack: list = field(default_factory=lambda: ["orchestrator"])

    @property
    def agent(self) -> str:
        return self.agent_stack[-1]

    def step(self, type_: str, name: str, summary: str, **extra) -> dict:
        s = {"i": len(self.steps) + 1, "t_ms": int((time.monotonic() - self.t0) * 1000), "agent": self.agent,
             "type": type_, "name": name, "summary": summary, **extra}
        self.steps.append(s)
        return s

    def add_evidence(self, items, claim: str) -> None:
        for e in items or []:
            if e and not any(x["doc"] == e["doc"] and x["page"] == e["page"] and x["quote"] == e["quote"] for x in self.evidence):
                self.evidence.append({"doc": e["doc"], "page": e["page"], "line": e.get("line"), "quote": e["quote"], "claim": claim})


CURRENT: contextvars.ContextVar[RunContext] = contextvars.ContextVar("CURRENT")
