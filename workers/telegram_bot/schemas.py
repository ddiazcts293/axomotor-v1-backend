from typing import Optional, Literal
from enum import Enum

from pydantic import Field, BaseModel

class SelectionType(str, Enum):
    TRIP_ID = "TRIP_ID"
    VEHICLE_ID = "VEHICLE_ID"
    INCIDENT_ID = "INCIDENT_ID"
    INCIDENT_CODE = "INCIDENT_CODE"
    OTHER = "OTHER"

class ActionButton(BaseModel):
    text: str = Field(description="Texto visible en el botón para el conductor")
    callback_alias: str = Field(
        description="Alias corto del valor que recibirá el agente si se presiona el botón. Usar el formato 'sel:{alias}'"
    )
    callback_value: Optional[str] = Field(
        default=None,
        description="Valor real asociado a la opción usado internamente. Almacena UUIDs, valores ENUM y códigos de incidencias."
    )

class BotResponse(BaseModel):
    active_flow: str = Field(description="Tarea en curso (ej. reportando_incidencia)")
    message: str = Field(description="Respuesta clara y breve para el conductor")
    buttons: list[ActionButton] = Field(
        default_factory=list,
        description="Botones interactivos opcionales para confirmar acciones o elegir opciones",
    )
    request_location: bool = Field(
        default=False,
        description="Activar en True solo si se necesita que el conductor envíe su ubicación GPS actual para reportar una incidencia",
    )
    selection_type: Optional[SelectionType] = Field(
        default=None,
        description="Tipo de selección (viaje, vehículo, incidencia, código, otro). Dejar vacío si no se requiere seleccionar nada."
    )
