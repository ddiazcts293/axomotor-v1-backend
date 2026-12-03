from datetime import datetime
from typing import Annotated, Any, Optional
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from utils.logger import get_logger
from .client import ApiError, api_request
from .config import settings
from .media import build_form, prepare_file
from .schemas import (
    DriverTripStatusName,
    IncidentCategoryName,
    IncidentCodeValue,
    IncidentComments,
    IncidentDescription,
    IncidentStatusName,
    EnumFieldName,
    Latitude,
    Limit,
    Longitude,
    Offset,
    ServiceStatusName,
    TelegramId,
    TripStatusName,
)
from .utils import (
    shape_code,
    shape_incident,
    shape_list,
    shape_media,
    shape_profile,
    shape_service,
    shape_trip_detail,
    shape_vehicle,
    TRIP_STATUS_DICT,
    VEHICLE_TYPE_DICT,
    VEHICLE_STATUS_DICT,
    VEHICLE_SERVICE_STATUS_DICT,
    EVENT_CATEGORY_DICT,
    SEVERITY_LEVEL_DICT,
    PRIORITY_LEVEL_DICT,
    INCIDENT_STATUS_DICT,
    MEDIA_TYPE_DICT,
)

# Configuración de logger

logger = get_logger()

# Ruta del catálogo de códigos, relativa a /api/v1 (no incluir ese prefijo)
CODES_PATH = "/codes/"

mcp = MCPServer(
    "axomotor",
    version="0.2.0",
    instructions=(
        "Herramientas para consultar y registrar información de un conductor de AxoMotor "
        "(perfil, viajes, vehículo, incidencias, evidencias, servicios y códigos). "
        "Todas requieren el identificador de Telegram del conductor que hace la solicitud."
    ),
)

# Herramientas de lectura

@mcp.tool()
async def get_my_profile(telegram_user_id: TelegramId) -> dict[str, Any]:
    """Obtiene el perfil del conductor (licencia, estado) y los datos de su usuario."""
    result = await api_request("GET", "/drivers/me", telegram_user_id)
    return shape_profile(result.data)


@mcp.tool()
async def list_my_trips(
    telegram_user_id: TelegramId,
    status: Annotated[Optional[TripStatusName], Field(description="Filtra por estado del viaje.")] = None,
    from_date: Annotated[Optional[datetime], Field(description="Salida mínima, en formato ISO 8601.")] = None,
    to_date: Annotated[Optional[datetime], Field(description="Salida máxima, en formato ISO 8601.")] = None,
    limit: Limit = 10,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista los viajes asignados al conductor, del más reciente al más antiguo."""
    result = await api_request(
        "GET", "/trips/", telegram_user_id,
        params={
            "status": status,
            "from_date": from_date.isoformat() if from_date else None,
            "to_date": to_date.isoformat() if to_date else None,
            "limit": limit,
            "offset": offset,
        },
    )
    return shape_list(result, shape_trip_detail)


@mcp.tool()
async def get_trip(
    telegram_user_id: TelegramId,
    trip_id: Annotated[UUID, Field(description="Identificador del viaje.")],
) -> dict[str, Any]:
    """Obtiene el detalle de un viaje del conductor: origen, destino, fechas, estado y vehículo."""
    result = await api_request("GET", f"/trips/{trip_id}", telegram_user_id)
    return shape_trip_detail(result.data)


@mcp.tool()
async def get_trip_vehicle(
    telegram_user_id: TelegramId,
    trip_id: Annotated[UUID, Field(description="Identificador del viaje.")],
) -> dict[str, Any]:
    """Obtiene los datos del vehículo asignado a un viaje del conductor."""
    result = await api_request("GET", f"/trips/{trip_id}", telegram_user_id)
    vehicle = result.data.get("vehicle") if isinstance(result.data, dict) else None
    if not isinstance(vehicle, dict):
        return {"message": "El viaje no tiene un vehículo asignado."}
    return shape_vehicle(vehicle)


@mcp.tool()
async def list_incidents(
    telegram_user_id: TelegramId,
    trip_id: Annotated[Optional[UUID], Field(description="Si se indica, solo las incidencias de ese viaje.")] = None,
    reported_by_me: Annotated[
        bool, Field(description="Si es verdadero, solo las incidencias que registró este mismo conductor.")
    ] = False,
    status: Annotated[Optional[IncidentStatusName], Field(description="Filtra por estado de la incidencia.")] = None,
    limit: Limit = 10,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista las incidencias de los viajes del conductor, de la más reciente a la más antigua."""
    created_by_id = None
    if reported_by_me:
        profile = await api_request("GET", "/drivers/me", telegram_user_id)
        created_by_id = profile.data.get("user_id")

    result = await api_request(
        "GET", "/incidents/", telegram_user_id,
        params={
            "trip_id": trip_id,
            "created_by_id": created_by_id,
            "status": status,
            "limit": limit,
            "offset": offset,
        },
    )
    return shape_list(result, shape_incident)


@mcp.tool()
async def list_vehicle_services(
    telegram_user_id: TelegramId,
    vehicle_id: Annotated[UUID, Field(description="Identificador del vehículo.")],
    status: Annotated[
        Optional[ServiceStatusName],
        Field(description="Filtra por estado. Usa COMPLETED para los servicios ya realizados."),
    ] = None,
    limit: Limit = 10,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista los servicios de mantenimiento de un vehículo que ha usado el conductor."""
    result = await api_request(
        "GET", "/vehicle_services/", telegram_user_id,
        params={
            "vehicle_id": vehicle_id,
            "service_status": status,
            "limit": limit,
            "offset": offset,
        },
    )
    return shape_list(result, shape_service)


@mcp.tool()
async def list_incident_codes(
    telegram_user_id: TelegramId,
    category: Annotated[
        Optional[IncidentCategoryName], Field(description="Filtra por categoría de incidencia.")
    ] = None,
) -> dict[str, Any]:
    """Obtiene el catálogo de códigos de incidencia habilitados. Úsalo antes de registrar una incidencia."""
    result = await api_request(
        "GET", CODES_PATH, telegram_user_id,
        params={"type": "INCIDENT", "is_enabled": True, "category": category, "limit": 100},
    )
    return shape_list(result, shape_code)


@mcp.tool()
def get_enum_values(
    telegram_user_id: TelegramId,
    enum_field: Annotated[EnumFieldName, Field(description="Filtra por modelo y campo.")],
) -> dict[str, str]:
    """
    Obtiene un diccionario de los valores y traducciones para los campos que aceptan valores ENUM.
    Úsalo antes de solicitar un valor para un campo de opciones definidas.
    """
    match enum_field:
        case "VEHICLE_TYPE":
            return VEHICLE_TYPE_DICT
        case "VEHICLE_STATUS":
            return VEHICLE_STATUS_DICT
        case "TRIP_STATUS":
            return TRIP_STATUS_DICT
        case "INCIDENT_CATEGORY":
            return EVENT_CATEGORY_DICT
        case "INCIDENT_SEVERITY":
            return SEVERITY_LEVEL_DICT
        case "INCIDENT_PRIORITY":
            return PRIORITY_LEVEL_DICT
        case "INCIDENT_STATUS":
            return INCIDENT_STATUS_DICT
        case "SERVICE_STATUS":
            return VEHICLE_SERVICE_STATUS_DICT
        case "MEDIA_TYPE":
            return MEDIA_TYPE_DICT
        case _:
            { }


# Herramientas de escritura


@mcp.tool()
async def update_trip_status(
    telegram_user_id: TelegramId,
    trip_id: Annotated[UUID, Field(description="Identificador del viaje.")],
    status: Annotated[DriverTripStatusName, Field(description="Nuevo estado del viaje.")],
) -> dict[str, Any]:
    """Cambia el estado de un viaje del conductor (por ejemplo ON_ROUTE al iniciarlo o FINISHED al terminarlo).
    Solo aplica a viajes propios que no estén cerrados."""
    result = await api_request(
        "PUT", f"/trips/{trip_id}", telegram_user_id, json={"status": status}
    )
    return shape_trip_detail(result.data)


@mcp.tool()
async def create_incident(
    telegram_user_id: TelegramId,
    trip_id: Annotated[UUID, Field(description="Identificador del viaje donde ocurrió la incidencia.")],
    code: IncidentCodeValue,
    description: IncidentDescription,
    latitude: Optional[Latitude] = None,
    longitude: Optional[Longitude] = None,
    related_incident_id: Annotated[
        Optional[UUID],
        Field(description="Incidencia anterior del mismo viaje a la que da seguimiento."),
    ] = None,
) -> dict[str, Any]:
    """Registra una incidencia en un viaje del conductor. Antes consulta list_incident_codes para elegir
    el código. Devuelve la incidencia creada; usa su incident_id para adjuntar evidencias."""
    if (latitude is None) != (longitude is None):
        raise ApiError(422, "Indica la latitud y la longitud juntas, o ninguna de las dos.")

    body = {
        "trip_id": str(trip_id),
        "code": code,
        "description": description,
        "latitude": latitude,
        "longitude": longitude,
        "related_incident_id": str(related_incident_id) if related_incident_id else None,
    }
    body = {key: value for key, value in body.items() if value is not None}

    result = await api_request("POST", "/incidents/", telegram_user_id, json=body)
    return shape_incident(result.data)


@mcp.tool()
async def update_incident(
    telegram_user_id: TelegramId,
    incident_id: Annotated[UUID, Field(description="Identificador de la incidencia.")],
    code: Optional[IncidentCodeValue] = None,
    description: Optional[IncidentDescription] = None,
) -> dict[str, Any]:
    """Corrige el código, la descripción o los comentarios de una incidencia que registró el conductor.
    No se puede modificar una incidencia ya cerrada."""
    body = {
        key: value
        for key, value in {"code": code, "description": description}.items()
        if value is not None
    }
    if not body:
        raise ApiError(422, "Indica al menos un campo para actualizar: code, description o comments.")

    result = await api_request("PUT", f"/incidents/{incident_id}", telegram_user_id, json=body)
    return shape_incident(result.data)


@mcp.tool()
async def upload_incident_media(
    telegram_user_id: TelegramId,
    incident_id: Annotated[UUID, Field(description="Identificador de la incidencia a la que se adjunta.")],
    file_name: Annotated[
        str,
        Field(
            min_length=1,
            max_length=255,
            description=(
                "Nombre del archivo (solo el nombre, sin carpetas) dentro de la carpeta compartida de "
                "evidencias. Formatos: jpg, jpeg, png, webp, mp4, webm y avi."
            ),
        ),
    ],
) -> dict[str, Any]:
    """Adjunta una foto o un video, ya guardado en la carpeta compartida, como evidencia de una incidencia
    de un viaje del conductor."""
    prepared = await prepare_file(file_name)

    # Confirma que la incidencia pertenece a un viaje del conductor antes de subir nada
    await api_request("GET", f"/incidents/{incident_id}", telegram_user_id)

    result = await api_request(
        "POST", "/incident_media/", telegram_user_id, data=build_form(incident_id, prepared)
    )
    return shape_media(result.data)


# Punto de entrada principal

if __name__ == "__main__":
    logger.info(
        "MCP Server started on http://%s:%s/mcp",
        settings.MCP_SERVER_HOST, settings.MCP_SERVER_PORT,
    )
    mcp.run(
        transport="streamable-http",
        host=settings.MCP_SERVER_HOST,
        port=settings.MCP_SERVER_PORT,
    )
