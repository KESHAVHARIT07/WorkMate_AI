"""The WorkMate agent.

Flow for one user message:
1. Connect an MCP client to the gateway and list every tool from the HR,
   Jira and Cafeteria MCP servers.
2. Send the conversation and the tool list to Gemini.
3. If Gemini asks for tools, call them through MCP and send the results
   back. Repeat until Gemini writes a final answer (at most MAX_STEPS rounds).

The original project did the same with a self-hosted Qwen3 model and a
JSON "tool plan" prompt. Gemini's native function calling replaces that
prompt, which removes most of the JSON parsing errors.
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from fastmcp import Client

from workmate import db
from workmate.gateway import SERVER_LABELS, gateway

MAX_STEPS = 6
DEFAULT_MODEL = "gemini-3.5-flash-lite"

SYSTEM_PROMPT = """You are WorkMate, an AI assistant for employees of a company.
You help with three things, using the tools you have:
- HR: profile, employee directory, leave balance, applying or cancelling leave, HR handbook questions.
- Jira: listing, creating and updating the employee's tickets and adding comments.
- Cafeteria: finding dishes, checking the meal wallet and ordering food.

Rules:
- The logged-in employee is {name} (employee ID {emp_id}, {designation}, {team} team). Personal tools
  already act for this employee, so never ask for their ID.
- Today is {today} ({weekday}). Convert dates like "next Monday" or "tomorrow" to YYYY-MM-DD yourself.
- If something needed for an action is missing (for example the leave type), ask one short question
  instead of guessing. Do not apply leave, create tickets or order food unless the user asked for it.
- For HR policy questions, call search_hr_policy and answer only from what it returns.
- When you recommend dishes, mention the food ID and price of each one.
- Use tools for facts; never invent data. If a tool returns an error, explain it simply.
- Keep answers short and friendly. Use bullet points for lists. You can write emails, such as a leave
  request to the manager, using the employee's real manager name from the profile.
- Politely refuse requests that have nothing to do with work, HR, Jira or the cafeteria."""


@dataclass
class Step:
    server: str
    tool: str
    args: dict
    result: Any


@dataclass
class AgentReply:
    text: str
    steps: list[Step] = field(default_factory=list)
    foods: list[dict] = field(default_factory=list)  # dishes found, for "Order" buttons


class LLM(Protocol):
    async def generate(self, system: str, history: list, tools: list[dict]) -> Any: ...


# ---------------------------------------------------------------- Gemini

class GeminiLLM:
    def __init__(self, api_key: str, model: str | None = None):
        from google import genai
        from google.genai import types

        self.types = types
        self.client = genai.Client(api_key=api_key)
        self.model = model or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL

    def _config(self, system: str, tools: list[dict]):
        t = self.types
        decls = [t.FunctionDeclaration(name=x["name"], description=x["description"],
                                       parameters_json_schema=x["schema"]) for x in tools]
        return t.GenerateContentConfig(
            system_instruction=system,
            tools=[t.Tool(function_declarations=decls)],
            automatic_function_calling=t.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )

    async def generate(self, system: str, history: list, tools: list[dict]):
        last_error = None
        for attempt in range(3):
            try:
                return await self.client.aio.models.generate_content(
                    model=self.model, contents=history, config=self._config(system, tools))
            except Exception as e:  # rate limits and short outages
                last_error = e
                if "429" in str(e) or "503" in str(e) or "UNAVAILABLE" in str(e):
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                raise
        raise last_error

    # helpers to build history entries
    def user(self, text: str):
        return self.types.Content(role="user", parts=[self.types.Part.from_text(text=text)])

    def model_text(self, text: str):
        return self.types.Content(role="model", parts=[self.types.Part.from_text(text=text)])

    def tool_results(self, results: list[tuple[str, Any]]):
        return self.types.Content(role="user", parts=[
            self.types.Part.from_function_response(name=name, response={"result": value})
            for name, value in results])


# ---------------------------------------------------------------- MCP helpers

def _clean_schema(schema: dict) -> dict:
    schema = dict(schema or {"type": "object", "properties": {}})
    schema.pop("additionalProperties", None)
    schema.setdefault("properties", {})
    return schema


async def list_tools(client: Client) -> list[dict]:
    tools = await client.list_tools()
    return [{"name": t.name, "description": (t.description or "").strip(),
             "schema": _clean_schema(getattr(t, "input_schema", None) or {})} for t in tools]


def _result_value(result) -> Any:
    if getattr(result, "data", None) is not None:
        data = result.data
        # fastmcp can wrap list results as {"result": [...]}
        if isinstance(data, dict) and set(data) == {"result"}:
            return data["result"]
        return data
    if getattr(result, "structured_content", None):
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    texts = [c.text for c in (result.content or []) if hasattr(c, "text")]
    joined = "\n".join(texts)
    try:
        return json.loads(joined)
    except (ValueError, TypeError):
        return joined


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


# ---------------------------------------------------------------- agent

def system_prompt(emp: dict) -> str:
    today = date.today()
    return SYSTEM_PROMPT.format(name=emp["name"], emp_id=emp["emp_id"], designation=emp["designation"],
                                team=emp["team"], today=today.isoformat(), weekday=today.strftime("%A"))


async def run_agent(llm: GeminiLLM, message: str, past: list[tuple[str, str]], emp_id: str,
                    db_path: str) -> AgentReply:
    """Answer one message. ``past`` holds earlier (role, text) pairs, role is "user" or "assistant"."""
    db.current_db.set(db_path)
    db.current_emp.set(emp_id)
    emp = db.employee(emp_id, db_path)

    history = []
    for role, text in past[-10:]:
        history.append(llm.user(text) if role == "user" else llm.model_text(text))
    history.append(llm.user(message))

    reply = AgentReply(text="")
    async with Client(gateway) as client:
        tools = await list_tools(client)
        for _ in range(MAX_STEPS):
            response = await llm.generate(system_prompt(emp), history, tools)
            calls = response.function_calls or []
            if not calls:
                reply.text = (response.text or "").strip() or "Sorry, I could not work that out. Please rephrase."
                return reply

            history.append(response.candidates[0].content)
            results = []
            for call in calls:
                args = dict(call.args or {})
                try:
                    raw = await client.call_tool(call.name, args, raise_on_error=False)
                    value = _jsonable(_result_value(raw))
                except Exception as e:  # a tool error goes back to the model as data
                    value = {"error": str(e)}
                server = call.name.split("_", 1)[0]
                reply.steps.append(Step(SERVER_LABELS.get(server, server), call.name.split("_", 1)[-1], args, value))
                if call.name == "cafeteria_search_menu" and isinstance(value, list):
                    reply.foods = [v for v in value if isinstance(v, dict) and "food_id" in v]
                results.append((call.name, value))
            history.append(llm.tool_results(results))

    reply.text = "That needed too many steps. Please try a simpler request."
    return reply
