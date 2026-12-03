import asyncio
import os
from typing import Literal, Optional

import httpx
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from pydantic_ai import Agent, RunContext
from pydantic_ai.settings import ModelSettings
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from utils.logger import get_logger
from .config import settings
from .schemas import ActionButton, BotResponse, SelectionType
from .bot_context import BotContext, inject_real_id, hide_internal_id
from .chat_context import ChatContext

# Agente con MCP

logger = get_logger()

mcp_server = MCPToolset(
    client=settings.TELEGRAM_BOT_MCP_SERVER_HOST,
    process_tool_call=inject_real_id
).prepared(hide_internal_id)

model = OpenRouterModel(
    settings.AGENT_MODEL,
    provider=OpenRouterProvider(api_key=settings.AGENT_OPENROUTER_API_KEY)
)

axo_agent = Agent(
    model=model,
    output_type=BotResponse,
    toolsets=[mcp_server],
    model_settings=ModelSettings(max_tokens=1024, temperature=0.2),
    system_prompt=(
        "Eres el asistente operativo de monitoreo vehicular para conductores AxoMotor. "
        "Controlas la interfaz de Telegram mediante el objeto BotResponse. "
        "Usa las herramientas MCP para consultar viajes, consultar información o registrar incidencias en el sistema. "
        "Antes de finalizar un viaje o registrar una incidencia crítica, muestra botones de confirmación. "
        "REGLAS ESTRICTAS DE FORMATO PARA EL CONDUCTOR:\n"
        "- Todas tus respuestas deben ser en formato Markdown básico "
        "(usar '\\' como caracter de escape antes de '_', '*', '`', '[').\n"
        "- NUNCA escribas UUIDs, hashes, IDs internos ni fragmentos de identificadores en 'mensaje'. "
        "Refiérete a los viajes por su destino, placas o número de opción (ej. 'Viaje #1 a Almacén Otay').\n"
        "- NUNCA muestres nombres de enums o códigos técnicos en mayúsculas/guiones bajos "
        "Tradúcelos siempre a lenguaje natural (ej. 'En ruta') o consulta los diccionarios de valores para los campos enum.\n"
        "- Los IDs internos úsalos únicamente dentro de 'callback_data' de los botones o al invocar herramientas."
    ),
)

# Prompt de sistema

@axo_agent.system_prompt
def inject_operative_context(ctx: RunContext[BotContext]) -> str:
    context = ctx.deps.context
    lines = ["CONTEXTO OPERATIVO ACTUAL DEL CONDUCTOR:"]
    value = context.value

    if value is not None:
        match context.selection_type:
            case SelectionType.TRIP_ID:
                lines.append(
                    f"- Viaje activo seleccionado: {context.summary} (ID interno: {value}). "
                    "Si el conductor reporta una incidencia, envía ubicación o pide finalizar, "
                    "usa este viaje automáticamente sin volver a preguntarlo."
                )
            case SelectionType.INCIDENT_ID:
                lines.append(
                    f"- Incidente seleccionado: '{context.summary}' (ID interno: {value}). "
                    "Si el conductor añade detalles, envía ubicación o pide finalizar, "
                    "usa este incidente automáticamente sin volver a preguntarlo."
                )
            case SelectionType.VEHICLE_ID:
                lines.append(
                    f"- Vehículo seleccionado (ID interno: {value}). "
                    "Si el conductor pide ver el historial de servicios, "
                    "usa este vehículo automáticamente sin volver a preguntarlo."
                )
            case _:
                lines.append("- Aún no hay un viaje seleccionado en esta conversación.")

    if context.active_flow:
        lines.append(f"- Tarea en curso: {context.active_flow}. Continúa este flujo con los nuevos datos que envíe.")

    return "\n".join(lines)

# Bot con AIOGRM

bot = Bot(token=settings.TELEGRAM_BOT_API_KEY)
dp = Dispatcher()

# Memoria simple en RAM por chat (se puede mover a Redis o PostgreSQL)
chat_history: dict[int, list] = {}
chat_contexts: dict[int, ChatContext] = {}

def build_keyboard(decision: BotResponse, context: ChatContext):
    if decision.request_location:
        return ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="📍 Enviar mi ubicación actual", request_location=True)]],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
    if decision.buttons:
        context.value_aliases.clear()
        rows = []
        for b in decision.buttons:
            rows.append([InlineKeyboardButton(text=b.text, callback_data=b.callback_alias)])
            if b.callback_value is not None:
                context.value_aliases[b.callback_alias] = b.callback_value
        return InlineKeyboardMarkup(inline_keyboard=rows)
    return ReplyKeyboardRemove()

async def run_agent_and_respond(chat_id: int, user_id: int, user_input: Optional[str]):
    await bot.send_chat_action(chat_id=chat_id, action="typing")
    history = chat_history.get(chat_id, [])
    context = chat_contexts.setdefault(chat_id, ChatContext())

    try:
        result = await axo_agent.run(
            user_input,
            deps=BotContext(user_id, context),
            message_history=history,
        )

        # Guarda los últimos 10 turnos de conversación
        chat_history[chat_id] = result.all_messages()[-6:]

        decision: BotResponse = result.output
        context.active_flow = decision.active_flow
        context.selection_type = decision.selection_type

        await bot.send_message(
            chat_id=chat_id,
            text=decision.message,
            reply_markup=build_keyboard(decision, context),
            parse_mode="Markdown"
        )
    except Exception as e:
        logger.critical(e)
        await bot.send_message(
            chat_id=chat_id,
            text="Lo siento, pero por el momento no puedo responder a tu solicitud apropiadamente 😢",
        )

# A. Vinculación Deep Linking (/start <token>) -> Directo a FastAPI sin gastar tokens de IA
@dp.message(CommandStart(deep_link=True))
async def cmd_start_vinculacion(message: types.Message, command: CommandObject):
    token = command.args
    telegram_id = message.from_user.id if message.from_user is not None else None

    logger.info(f"Telegram {telegram_id}, token: {token}")

    if telegram_id is None:
        logger.warning(f"Missing Telegram User Id")
        await message.answer("❌ Identificador de cuenta no encontrado. Intenta comunicarte desde una cuenta de usuario de Telegram.")
        return
    if token is None or len(token) <= 5:
        logger.warning(f"Missing token access attempt from Telegram user {telegram_id}")
        await message.answer("❌ Acceso denegado. Se requiere de un enlace de acceso para continuar.")
        return

    async with httpx.AsyncClient(base_url=settings.TELEGRAM_BOT_API_HOST) as client:
        resp = await client.post(
            "/api/v1/drivers/redeem_link",
            json={"token": token.removeprefix("link_"), "telegram_user_id": telegram_id},
            headers={"X-Bot-API-Key": settings.X_BOT_API_KEY},
        )

    if resp.is_success:
        logger.info(f"Telegram user {telegram_id} linked successfully")
        await message.answer("✅ Cuenta vinculada correctamente. ¿En qué te ayudo con tu ruta hoy?")
    else:
        logger.warning(f"Invalid or expired token received from Telegram user {telegram_id}")
        await message.answer("❌ El enlace es inválido o expiró. Genera uno nuevo desde tu perfil web.")

# B. Mensajes de text libre -> Controlados por el Agente
@dp.message(F.text)
async def handle_text(message: types.Message):
    assert message.from_user is not None
    await run_agent_and_respond(
        chat_id=message.chat.id,
        user_id=message.from_user.id,
        user_input=message.text,
    )

# C. Ubicación GPS enviada por el conductor -> Controlada por el Agente
@dp.message(F.location)
async def handle_location(message: types.Message):
    assert message.location is not None
    assert message.from_user is not None
    lat = message.location.latitude
    lon = message.location.longitude
    await run_agent_and_respond(
        chat_id=message.chat.id,
        user_id=message.from_user.id,
        user_input=f"[El conductor compartió su ubicación GPS: latitud={lat}, longitud={lon}]",
    )

# D. Clics en buttons Inline generados por el Agente -> Devueltos al Agente

@dp.callback_query(F.data.startswith("sel:"))
async def handle_selection(callback: types.CallbackQuery):
    assert callback.message is not None
    await callback.answer()
    chat_id = callback.message.chat.id
    context = chat_contexts.setdefault(chat_id, ChatContext())

    alias = callback.data.split(":", 1)[1] # type: ignore
    context.value = context.value_aliases.get(alias, alias)
    context.summary = callback.message.text  # type: ignore

    await run_agent_and_respond(
        chat_id=chat_id,
        user_id=callback.from_user.id,
        user_input=f"[El conductor seleccionó este valor: {context.value}]",
    )


async def main():
    async with mcp_server:
        await dp.start_polling(bot)

if __name__ == "__main__":
    logger.info("Telegram Bot started!")
    logger.info(f"Using model {settings.AGENT_MODEL}")
    asyncio.run(main())
