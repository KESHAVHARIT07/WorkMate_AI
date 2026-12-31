"""Helpers shared by the tests: call MCP tools and fake Gemini responses."""
import asyncio

from fastmcp import Client
from google.genai import types as T

from workmate.agent import GeminiLLM, _result_value
from workmate.gateway import gateway


def call(tool: str, **args):
    async def _run():
        async with Client(gateway) as client:
            return _result_value(await client.call_tool(tool, args, raise_on_error=False))
    return asyncio.run(_run())


def list_tool_names():
    async def _run():
        async with Client(gateway) as client:
            return [t.name for t in await client.list_tools()]
    return asyncio.run(_run())


class ScriptedLLM(GeminiLLM):
    """Stands in for Gemini. Each script entry is either final text or a list of (tool, args) calls."""

    def __init__(self, script):
        self.types = T
        self.script = list(script)
        self.model = "scripted"
        self.histories = []

    async def generate(self, system, history, tools):
        self._config(system, tools)  # make sure every tool schema converts to a Gemini declaration
        self.histories.append(list(history))
        step = self.script.pop(0)
        if isinstance(step, str):
            parts = [T.Part.from_text(text=step)]
        else:
            parts = [T.Part.from_function_call(name=n, args=a) for n, a in step]
        return T.GenerateContentResponse(candidates=[T.Candidate(content=T.Content(role="model", parts=parts))])
