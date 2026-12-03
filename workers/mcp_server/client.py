import asyncio
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from aiohttp import ClientError, ClientSession, ClientTimeout
from mcp.server.mcpserver.exceptions import ToolError

from .config import settings

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"


class ApiError(ToolError):
    """Error de la API con un mensaje listo para mostrarse al agente."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class ApiResult:
    data: Any
    total: Optional[int] = None


def _format_detail(detail: Any) -> str:
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if isinstance(item, dict):
                location = ".".join(str(part) for part in item.get("loc", [])[1:])
                message = str(item.get("msg"))
                parts.append(f"{location}: {message}" if location else message)
            else:
                parts.append(str(item))
        return "; ".join(parts)
    return str(detail)


def _message_for(status: int, detail: Any) -> str:
    text = _format_detail(detail) if detail else ""

    if status == 400:
        return f"Solicitud inválida: {text}"
    if status == 401:
        return (
            "El servidor MCP no pudo autenticarse con el sistema "
            "(clave de API inválida). Avisa al administrador."
        )
    if status == 403:
        if "No user is associated" in text:
            return (
                "Esta cuenta de Telegram no está vinculada a ningún conductor. "
                "Debe vincularla desde la plataforma web."
            )
        if "Inactive user" in text:
            return "Tu usuario está deshabilitado en el sistema."
        return f"No tienes permiso para esta acción: {text}"
    if status == 404:
        return "No se encontró lo solicitado, o no pertenece a este conductor."
    if status == 409:
        return f"No se pudo guardar por un conflicto: {text}"
    if status in (413, 415, 422):
        return f"Los datos enviados no son válidos: {text}"
    if status >= 500:
        return "El sistema tuvo un error interno. Intenta de nuevo en unos minutos."
    return f"Error {status}: {text}"


def _clean_params(params: Optional[dict]) -> dict:
    # aiohttp no acepta None ni bool en los parámetros de consulta
    cleaned: dict = {}
    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, Enum):
            value = value.value
        cleaned[key] = value
    return cleaned


async def _read_body(response) -> Any:
    if response.status == 204:
        return None
    try:
        return await response.json(content_type=None)
    except ValueError:
        return await response.text()


async def api_request(
    method: str,
    path: str,
    telegram_user_id: int,
    *,
    params: Optional[dict] = None,
    json: Any = None,
    data: Any = None,
) -> ApiResult:
    """Llama a la API en nombre de un usuario de Telegram (encabezados del bot)."""
    headers = {
        "X-Bot-API-Key": settings.X_BOT_API_KEY,
        "X-Telegram-User-Id": str(telegram_user_id),
    }
    url = f"{settings.MCP_API_HOST.rstrip('/')}{API_PREFIX}{path}"
    timeout = ClientTimeout(total=settings.MCP_REQUEST_TIMEOUT_SECONDS)

    try:
        async with ClientSession(headers=headers, timeout=timeout) as http:
            async with http.request(
                method, url, params=_clean_params(params), json=json, data=data
            ) as response:
                body = await _read_body(response)

                if not response.ok:
                    detail = body.get("detail") if isinstance(body, dict) else body
                    logger.warning("API %s %s -> %s", method, url, response.status)
                    raise ApiError(response.status, _message_for(response.status, detail))

                total = response.headers.get("X-Total-Count")
                return ApiResult(data=body, total=int(total) if total else None)
    except asyncio.TimeoutError:
        raise ApiError(504, "El sistema tardó demasiado en responder. Intenta de nuevo.") from None
    except ClientError:
        logger.exception("Could not reach the API at %s", url)
        raise ApiError(503, "No se pudo conectar con el sistema. Intenta de nuevo en unos minutos.") from None