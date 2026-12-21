"""Deep Agents 그래프 조립: 오케스트레이터 + 서브에이전트 3종 + 계획(todos) + 승인 인터럽트."""
from __future__ import annotations

import os
import re
import threading
import time

from deepagents import GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent, register_harness_profile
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
    """OPENAI_API_KEY가 있으면 OpenAI 호환 엔드포인트(ChatOpenAI), 없으면 규칙 정책 모델."""
    if os.environ.get("OPENAI_API_KEY") and not force_policy:
        return {"engine": "llm", "provider": "openai-compatible", "model": os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
                "base_url": os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"), "llm_called": True,
                "note": "OpenAI 호환 Chat Completions API로 실제 LLM을 호출했다. 계획·도구 선택·요구사항 추출·변경 판별·초안 점검·문의 초안을 "
                        "모델이 판단했고, 호출별 모델명·토큰 사용량은 records의 llm_usage에 기록했다. "
                        "일정표·체크리스트 서식과 저장소 저장은 결정적 보조 도구(write_schedule, format_checklist 등)가 맡는다."}
    return {"engine": "rule-policy", "provider": "none", "model": "RulePolicyModel(결정적 규칙 엔진)", "base_url": None, "llm_called": False,
            "note": "모델 API 호출 없음. deepagents 그래프·도구·서브에이전트·승인 인터럽트는 실제로 실행되고, "
                    "LLM이 내릴 판단 자리를 규칙 엔진(agents/rules.py)의 결정적 절차가 대신했다."}


def _make_chat_openai(model: str, base_url: str | None):
    """OpenAI 호환 ChatOpenAI. Gemini 엔드포인트면 thought_signature를 보존하는 하위 클래스를 쓴다."""
    from langchain_openai import ChatOpenAI  # 키가 있을 때만 필요
    kw = {"model": model, "base_url": base_url, "temperature": 0, "max_tokens": 8192, "timeout": 180, "max_retries": 2}
    if base_url and "generativelanguage.googleapis.com" in base_url:
        return _gemini_chat_class(ChatOpenAI)(**kw)
    return ChatOpenAI(**kw)


_GEMINI_CHAT_CLASS = None
_GEMINI_GATE = {"lock": threading.Lock(), "last": 0.0}


def _gemini_wait_slot() -> None:
    """무료 등급의 낮은 분당 요청 한도(예: Flash Lite 15 RPM)를 넘지 않도록 호출 간격을 둔다."""
    interval = 60.0 / float(os.environ.get("GEMINI_RPM", "14"))
    with _GEMINI_GATE["lock"]:
        wait = _GEMINI_GATE["last"] + interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _GEMINI_GATE["last"] = time.monotonic()


def _gemini_chat_class(ChatOpenAI):
    """Gemini 3의 함수 호출에는 thought_signature(extra_content.google)가 따라붙어야 한다.

    OpenAI 호환 엔드포인트는 이 값을 assistant 메시지의 tool_call.extra_content로 그대로 돌려보내야만
    다음 턴을 400(INVALID_ARGUMENT: Function call is missing a thought_signature) 없이 이어 간다.
    LangChain ChatOpenAI는 응답을 AIMessage로 바꿀 때 extra_content를 버리므로, 응답에서 꺼내
    additional_kwargs에 보관했다가 요청 페이로드에 다시 붙인다.
    """
    global _GEMINI_CHAT_CLASS
    if _GEMINI_CHAT_CLASS is not None:
        return _GEMINI_CHAT_CLASS

    class GeminiChatOpenAI(ChatOpenAI):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            from langchain_openai.chat_models.base import OpenAIRateLimitError
            retries = 4
            for attempt in range(retries + 1):
                _gemini_wait_slot()
                try:
                    return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
                except Exception as e:
                    if attempt >= retries or not isinstance(e, OpenAIRateLimitError):
                        raise
                    text = f"{e} {getattr(e, 'body', '')}"
                    m = re.search(r"retry in ([0-9.]+)s", text) or re.search(r"retryDelay'?:? '?([0-9]+)s", text)
                    delay = (float(m.group(1)) + 1.5) if m else 20.0 * (attempt + 1)
                    time.sleep(min(delay, 90))

        def _create_chat_result(self, response, generation_info=None):
            result = super()._create_chat_result(response, generation_info)
            raw = response if isinstance(response, dict) else response.model_dump()
            for gen, choice in zip(result.generations, raw.get("choices") or []):
                msg = getattr(gen, "message", None)
                raw_msg = choice.get("message") or {}
                if msg is None:
                    continue
                sigs = {tc.get("id"): tc["extra_content"] for tc in (raw_msg.get("tool_calls") or []) if tc.get("extra_content")}
                if sigs:
                    msg.additional_kwargs["_google_extra_content"] = sigs
                if raw_msg.get("extra_content"):
                    msg.additional_kwargs["_google_message_extra_content"] = raw_msg["extra_content"]
            return result

        def _get_request_payload(self, input_, *, stop=None, **kwargs):
            payload = super()._get_request_payload(input_, stop=stop, **kwargs)
            messages = self._convert_input(input_).to_messages()
            pmsgs = payload.get("messages") or []
            if len(pmsgs) != len(messages):
                return payload
            for m, pm in zip(messages, pmsgs):
                ak = getattr(m, "additional_kwargs", None) or {}
                sigs = ak.get("_google_extra_content")
                if sigs and pm.get("tool_calls"):
                    for tc in pm["tool_calls"]:
                        if tc.get("id") in sigs:
                            tc["extra_content"] = sigs[tc["id"]]
                if ak.get("_google_message_extra_content") and pm.get("role") == "assistant":
                    pm["extra_content"] = ak["_google_message_extra_content"]
            return payload

    _GEMINI_CHAT_CLASS = GeminiChatOpenAI
    return GeminiChatOpenAI


def make_model(role: str, info: dict, now: str):
    if info["engine"] == "llm":
        # 역할별 모델을 바꿀 수 있다(예: OPENAI_MODEL_DRAFT_REVIEWER). 없으면 OPENAI_MODEL.
        model = os.environ.get(f"OPENAI_MODEL_{role.upper().replace('-', '_')}") or info["model"]
        return _make_chat_openai(model, info["base_url"])
    return RulePolicyModel(role=role, now=now)


# deepagents가 기본으로 붙이는 가상 파일시스템 도구(ls·read_file·write_file·edit_file·glob·grep·execute)는
# 이 에이전트가 쓰지 않는다(읽기는 커스텀 read_document만 example/ 안에서 한다). LLM 모드에서는 도구 설명이
# 프롬프트 토큰의 절반을 차지하고 작은 모델을 헷갈리게 하므로, LLM 모델에 한해 기본 도구와 범용 서브에이전트를 끈다.
_BUILTIN_UNUSED = frozenset({"ls", "read_file", "write_file", "edit_file", "glob", "grep", "execute"})
_PROFILE_REGISTERED = False


def _ensure_llm_profile() -> None:
    global _PROFILE_REGISTERED
    if _PROFILE_REGISTERED:
        return
    register_harness_profile("openai", HarnessProfile(excluded_tools=_BUILTIN_UNUSED,
                                                       general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))
    _PROFILE_REGISTERED = True


def build_agent(info: dict, now: str):
    if info["engine"] == "llm":
        _ensure_llm_profile()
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
        name="deadline_keeper",
    )
