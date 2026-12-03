from typing import Annotated, Literal

from pydantic import Field

# Tipos de parámetros de las herramientas. Se definen aquí (sin importar
# los modelos del backend) para que el servidor MCP no dependa de la base de datos.

TelegramId = Annotated[
    int,
    Field(gt=0, description="Identificador de Telegram del usuario que hace la solicitud."),
]
Limit = Annotated[int, Field(ge=1, le=25, description="Máximo de resultados a devolver (1 a 25).")]
Offset = Annotated[int, Field(ge=0, description="Resultados que se omiten al inicio, para paginar.")]

EnumFieldName = Literal[
    "VEHICLE_TYPE", "VEHICLE_STATUS", "TRIP_STATUS", "INCIDENT_CATEGORY",
    "INCIDENT_SEVERITY", "INCIDENT_PRIORITY", "INCIDENT_STATUS",
    "SERVICE_STATUS", "MEDIA_TYPE",
]

TripStatusName = Literal[
    "PLANNED", "DELAYED", "ON_ROUTE", "AT_BASE", "STOPPED",
    "FINISHED", "CANCELLED", "ABORTED", "GPS_SIGNAL_LOST",
]
# Estados que un conductor puede asignar a su viaje
DriverTripStatusName = Literal["ON_ROUTE", "STOPPED", "AT_BASE", "FINISHED", "CANCELLED", "ABORTED"]
IncidentStatusName = Literal["OPEN", "IN_REVISION", "CLOSED", "DISCARDED"]
ServiceStatusName = Literal["PENDING", "IN_PROGRESS", "COMPLETED", "CANCELLED", "DISCARDED"]
IncidentCategoryName = Literal[
    "MECHANICAL", "ACCIDENT", "CARGO", "SECURITY", "ROUTE", "DRIVER", "OTHER",
]

IncidentCodeValue = Annotated[
    str,
    Field(
        min_length=1,
        max_length=12,
        description="Código de la incidencia, tomado de list_incident_codes (por ejemplo IN_HVY_TRAFF).",
    ),
]
IncidentDescription = Annotated[
    str, Field(min_length=2, max_length=500, description="Descripción de lo ocurrido.")
]
IncidentComments = Annotated[
    str, Field(min_length=2, max_length=500, description="Comentarios adicionales.")
]
Latitude = Annotated[
    float,
    Field(ge=-90, le=90, description="Latitud del lugar en grados decimales; se envía junto con la longitud."),
]
Longitude = Annotated[
    float,
    Field(ge=-180, le=180, description="Longitud del lugar en grados decimales; se envía junto con la latitud."),
]
