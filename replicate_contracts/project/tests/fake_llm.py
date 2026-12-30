"""A chat model that plays a script instead of calling OpenAI: each call
returns the next AIMessage of the script and records what it was sent."""

from typing import Any

from langchain_core.language_models.base import LangSmithParams
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field


class ScriptedLLM(BaseChatModel):
    script: list[AIMessage]
    model_name: str = "gpt-5.4-mini"
    sent: list = Field(default_factory=list)  # the messages of each call
    tool_names: list = Field(default_factory=list)  # the tools offered on the last call

    def _get_ls_params(self, stop: list[str] | None = None, **kwargs: Any) -> LangSmithParams:
        # Deep Agents finds the harness profile by provider:model.
        return LangSmithParams(ls_provider="openai", ls_model_name=self.model_name)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        self.tool_names = [convert_to_openai_tool(t)["function"]["name"] for t in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.sent = [*self.sent, list(messages)]
        return ChatResult(generations=[ChatGeneration(message=self.script[len(self.sent) - 1])])


def call(tool: str, call_id: str = "call_1", **args) -> AIMessage:
    """The LLM asks for one tool."""
    return AIMessage(content="", tool_calls=[{"id": call_id, "name": tool, "args": args}])


def final(answer: str, *sources: tuple[str, str]) -> AIMessage:
    """The LLM's last reply: the structured answer as JSON text."""
    import json

    body = {"answer": answer, "sources": [{"chunk_id": c, "quote": q} for c, q in sources]}
    return AIMessage(content=json.dumps(body))
