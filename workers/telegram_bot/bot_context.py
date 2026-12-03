from dataclasses import dataclass
from typing import Any, Optional, TYPE_CHECKING

from pydantic_ai import Agent, RunContext
from pydantic_ai.tools import ToolDefinition

if TYPE_CHECKING:
    from .chat_context import ChatContext

@dataclass
class BotContext:
    telegram_user_id: int
    context: "ChatContext"

# 1. Oculta 'telegram_user_id' al LLM para que ni siquiera tenga que pensarlo
async def hide_internal_id(
    ctx: RunContext[object], tool_defs: list[ToolDefinition]
) -> list[ToolDefinition]:
    cleaned = []
    for td in tool_defs:
        props = dict(td.parameters_json_schema.get("properties", {}))
        req = list(td.parameters_json_schema.get("required", []))
        props.pop("telegram_user_id", None)
        if "telegram_user_id" in req:
            req.remove("telegram_user_id")
        td.parameters_json_schema = {
            **td.parameters_json_schema,
            "properties": props,
            "required": req,
        }
        cleaned.append(td)
    return cleaned


# 2. Inyecta el ID real desde ctx.deps justo antes de enviar la petición al MCP
async def inject_real_id(
    ctx: RunContext[BotContext],
    call_tool: Any,
    name: str,
    tool_args: dict[str, Any],
) -> Any:
    tool_args["telegram_user_id"] = ctx.deps.telegram_user_id
    return await call_tool(name, tool_args)
