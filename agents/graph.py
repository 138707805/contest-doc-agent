"""Deep Agents 그래프 조립: 오케스트레이터 + 서브에이전트 3종 + 계획(todos) + 승인 인터럽트."""
from __future__ import annotations

import os

from deepagents import create_deep_agent
from langchain.agents.middleware import TodoListMiddleware
from langgraph.checkpoint.memory import InMemorySaver

from . import prompts
from .policy import RulePolicyModel
from .tools import ORCHESTRATOR_TOOLS, inspect_attachment, read_document, read_profile, read_requirements

SUBAGENTS = {
    "notice-analyst": ("공고 분석가: 공고문·정정 공지 원문에서 요구사항을 근거와 함께 추출하고 이전 상태와 비교해 실제 변경만 골라낸다.",
                       prompts.NOTICE_ANALYST, [read_document, read_requirements]),
    "draft-reviewer": ("초안 검수자: 지원서·제출 초안을 요구사항과 대조해 통과/주의/위험 체크리스트와 조치안을 만든다.",
                       prompts.DRAFT_REVIEWER, [inspect_attachment, read_document, read_requirements, read_profile]),
    "reply-writer": ("회신 초안 작성자: 정정 사항 등 주최 측에 확인할 점이 있으면 근거를 붙인 짧은 문의 초안을 쓴다.",
                     prompts.REPLY_WRITER, [read_requirements, read_profile]),
}


def model_info(force_policy: bool = False) -> dict:
    """OPENAI_API_KEY가 있으면 OpenAI 호환 엔드포인트, 없으면 규칙 정책 모델."""
    if os.environ.get("OPENAI_API_KEY") and not force_policy:
        return {"engine": "llm", "provider": "openai-compatible", "model": os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
                "base_url": os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"), "llm_called": True}
    return {"engine": "rule-policy", "provider": "none", "model": "RulePolicyModel(결정적 규칙 엔진)", "base_url": None, "llm_called": False,
            "note": "모델 API 호출 없음. deepagents 그래프·도구·서브에이전트·승인 인터럽트는 실제로 실행되고, "
                    "LLM이 내릴 판단 자리를 규칙 엔진(agents/rules.py)의 결정적 절차가 대신했다."}


def make_model(role: str, info: dict, now: str):
    if info["engine"] == "llm":
        from langchain_openai import ChatOpenAI  # 키가 있을 때만 필요
        return ChatOpenAI(model=info["model"], base_url=info["base_url"], temperature=0)
    return RulePolicyModel(role=role, now=now)


def build_agent(info: dict, now: str):
    subagents = [{"name": name, "description": desc, "system_prompt": prompt, "tools": tools, "model": make_model(name, info, now)}
                 for name, (desc, prompt, tools) in SUBAGENTS.items()]
    return create_deep_agent(
        model=make_model("orchestrator", info, now),
        tools=ORCHESTRATOR_TOOLS,
        system_prompt=prompts.ORCHESTRATOR,
        middleware=[TodoListMiddleware()],
        subagents=subagents,
        interrupt_on={"send_submission": {"allowed_decisions": ["approve", "reject"]}},
        checkpointer=InMemorySaver(),
        name="seoryujigi",
    )
