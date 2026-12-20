"""LangChain 콜백으로 Deep Agents 실행 단계(계획·서브에이전트·도구·모델 판단)를 앱 내 trace로 남긴다.

LangSmith 키가 있으면 같은 실행이 LangSmith에도 올라가고(LangChain 기본 트레이서),
키가 없어도 이 핸들러가 records/<id>.json 에 같은 정보를 남긴다.
"""
from __future__ import annotations

import json
import os
import time

from langchain_core.callbacks import BaseCallbackHandler

from .workspace import RunContext

KEEP_ARGS = 1200


def _content(output) -> str:
    if hasattr(output, "content"):
        return str(output.content)
    update = getattr(output, "update", None)  # task 도구는 Command(update={"messages": [ToolMessage]}) 를 돌려준다
    if isinstance(update, dict) and update.get("messages"):
        return str(update["messages"][-1].content)
    return str(output)


def _clip(s: str, n: int = KEEP_ARGS) -> str:
    return s if len(s) <= n else s[:n] + f"…(+{len(s) - n}자)"


def _args(inputs) -> dict:
    if not isinstance(inputs, dict):
        return {"input": _clip(str(inputs))}
    return {k: v for k, v in inputs.items() if k not in ("runtime", "tool_call_id", "state", "config")}


# 단계 요약은 300자에서 잘리므로 큰 인자(evidence 목록)가 앞에 오면 정작 보여 줄 내용(kind·title·markdown)이 잘린다.
# LLM이 도구 인자를 어떤 순서로 넘기든 화면에 보여 줄 핵심 키를 앞에 둔다.
_SUMMARY_KEY_ORDER = ("kind", "title", "markdown", "decision", "reason", "status_updates", "highlight_changes",
                      "destination", "channel", "files", "summary", "subagent_type", "notice_id", "path", "analysis")


def _summary_args(args: dict) -> dict:
    ordered = {k: args[k] for k in _SUMMARY_KEY_ORDER if k in args}
    ordered.update({k: v for k, v in args.items() if k not in ordered})
    return ordered


class TraceHandler(BaseCallbackHandler):
    def __init__(self, ctx: RunContext):
        self.ctx = ctx
        self.pending: dict = {}
        self.llm_started: dict = {}

    def on_chat_model_start(self, serialized, messages, *, run_id=None, **kwargs):
        if run_id is not None:
            self.llm_started[run_id] = time.monotonic()

    def on_llm_end(self, response, *, run_id=None, **kwargs):
        msg = getattr(response.generations[0][0], "message", None)
        if msg is None:
            return
        calls = [c["name"] for c in getattr(msg, "tool_calls", [])]
        text = msg.content if isinstance(msg.content, str) else json.dumps(msg.content, ensure_ascii=False)
        self.ctx.step("model" if calls else "final", "판단" if calls else "최종 응답", _clip(text, 600), next_tools=calls)
        # 실제 LLM 호출 추적: 모델명·토큰 사용량·응답 시간을 기록한다(규칙 정책 모델은 llm_output이 비어 기록되지 않음).
        out = response.llm_output or {}
        usage = out.get("token_usage") or out.get("usage") or {}
        t0 = self.llm_started.pop(run_id, None) if run_id is not None else None
        model = out.get("model_name") or out.get("model") or (kwargs.get("metadata") or {}).get("ls_model_name")
        if model or usage:
            self.ctx.llm_calls.append({"agent": self.ctx.agent, "model": model,
                                       "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                                       "completion_tokens": int(usage.get("completion_tokens") or 0),
                                       "total_tokens": int(usage.get("total_tokens") or 0),
                                       "ms": int((time.monotonic() - t0) * 1000) if t0 else None,
                                       "tool_calls": calls, "text_preview": _clip(text, 300)})

    def on_llm_error(self, error, *, run_id=None, **kwargs):
        self.llm_started.pop(run_id, None)
        self.ctx.step("model_error", self.ctx.agent, str(error)[:300])
    def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
        name = (serialized or {}).get("name") or kwargs.get("name", "?")
        args = _args(inputs if inputs is not None else input_str)
        ctx = self.ctx
        if name == "write_todos":
            ctx.step("plan", "write_todos", f"계획 {len(args.get('todos', []))}단계", todos=args.get("todos"))
        elif name == "task":
            sub = args.get("subagent_type", "?")
            ctx.step("subagent_start", sub, _clip(str(args.get("description", "")), 300))
            ctx.agent_stack.append(sub)
        else:
            ctx.step("tool", name, _clip(json.dumps(_summary_args(args), ensure_ascii=False, default=str), 300))
        self.pending[run_id] = (name, args, ctx.agent if name != "task" else ctx.agent_stack[-2], time.monotonic())

    def on_tool_end(self, output, *, run_id, **kwargs):
        name, args, agent, t = self.pending.pop(run_id, ("?", {}, self.ctx.agent, time.monotonic()))
        text = _content(output)
        if name == "task":
            self.ctx.agent_stack.pop()
            self.ctx.step("subagent_end", args.get("subagent_type", "?"), _clip(text, 400))
        self.ctx.tool_calls.append({"agent": agent, "name": name, "args": json.loads(json.dumps(args, ensure_ascii=False, default=str)),
                                    "result_preview": _clip(text, 800), "ms": int((time.monotonic() - t) * 1000)})

    def on_tool_error(self, error, *, run_id, **kwargs):
        name, args, agent, t = self.pending.pop(run_id, ("?", {}, self.ctx.agent, time.monotonic()))
        if name == "task":
            self.ctx.agent_stack.pop()
        self.ctx.step("tool_error", name, str(error)[:300])
        self.ctx.tool_calls.append({"agent": agent, "name": name, "args": args, "error": str(error)[:500], "ms": int((time.monotonic() - t) * 1000)})


def langsmith_status() -> dict:
    """LANGSMITH_API_KEY(또는 LANGCHAIN_API_KEY)가 있을 때만 LangSmith 트레이싱을 켠다."""
    if os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY"):
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_PROJECT", "contest-doc-agent")
        return {"enabled": True, "project": os.environ["LANGSMITH_PROJECT"]}
    return {"enabled": False, "note": "LangSmith 키 없음 — 앱 내 trace(records/*.json)만 기록"}
