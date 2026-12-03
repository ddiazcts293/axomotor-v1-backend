from typing import Any, Callable, Optional

from .client import ApiResult

# Campos clave que se extraen

PROFILE_KEYS = (
    "driver_id", "user_id", "license_number", "license_class",
    "license_iss_date", "license_exp_date", "is_enabled", "registered_at"
)
USER_KEYS = ("first_name", "last_name", "username", "email", "phone_number")
TRIP_KEYS = (
    "trip_id", "vehicle_id", "status",
    "departure_date", "arrive_date", "started_at", "finished_at",
    "distance", "average_speed",
)
PLACE_KEYS = ("name", "type", "address")
VEHICLE_SUMMARY_KEYS = ("vehicle_id", "plate_number", "brand", "model", "year", "type", "status")
VEHICLE_KEYS = VEHICLE_SUMMARY_KEYS + ("reg_number", "series_vin")
SERVICE_KEYS = (
    "service_id", "vehicle_id", "name", "description",
    "status", "date", "next_service_date",
)
CODE_KEYS = ("code", "description", "category", "severity")

# Diccionarios de enums

TRIP_STATUS_DICT = {
    "PLANNED": "Planeado",
    "DELAYED": "Atrasado",
    "ON_ROUTE": "En ruta",
    "AT_BASE": "En base",
    "STOPPED": "Detenido",
    "FINISHED": "Finalizado",
    "CANCELLED": "Cancelado",
    "ABORTED": "Abortado",
    "GPS_SIGNAL_LOST": "Sin comunicación",
}

VEHICLE_TYPE_DICT = {
    "PASSENGER_CAR": "Vehículo de pasajeros",
    "PICKUP": "Camioneta",
    "PANEL": "Panel",
    "VAN": "Van",
    "BUS": "Autobús",
    "TRUCK": "Camión",
}

VEHICLE_STATUS_DICT = {
    "OPERATIVE": "Operativo",
    "IN_USE": "En uso",
    "OUT_OF_SERVICE": "Fuera de servicio",
    "UNDER_MAINTENANCE": "En mantenimiento",
    "DOCUMENTS_EXPIRED": "Documentación expirada",
    "HELD_BY_AUTHORITIES": "Retenido por autoridades",
}

VEHICLE_SERVICE_STATUS_DICT = {
    "PENDING": "Pendiente",
    "IN_PROGRESS": "En progreso",
    "COMPLETED": "Completado",
    "CANCELLED": "Cancelado",
    "DISCARDED": "Descartado",
}

EVENT_CATEGORY_DICT = {
    "MECHANICAL": "Mecánico",
    "ACCIDENT": "Accidente",
    "CARGO": "Carga",
    "SECURITY": "Seguridad",
    "ROUTE": "Ruta",
    "DRIVER": "Conductor",
    "OTHER": "Otro"
}

SEVERITY_LEVEL_DICT = {
    "CRITICAL": "Crítica",
    "HIGH": "Alta",
    "MEDIUM": "Media",
    "LOW": "Baja",
    "INFO": "Informativo",
}

PRIORITY_LEVEL_DICT = {
    "LOW": "Baja",
    "MEDIUM": "Media",
    "HIGH": "Alta",
}

INCIDENT_STATUS_DICT = {
    "OPEN": "Abierta",
    "IN_REVISION": "En revisión",
    "CLOSED": "Cerrada",
    "DISCARDED": "Descartada",
}

MEDIA_TYPE_DICT = {
    "IMAGE": "Imagen",
    "VIDEO": "Vídeo",
}

def _to_readable(key: Optional[str], enum_dict: dict) -> str:
    if key is None:
        return "Desconocido"
    return enum_dict[key] if key in enum_dict else key


def _to_enum(value_str: str, enum_dict: dict) -> str:
    return next((key for key, value in enum_dict.items() if value == value_str), value_str)


def pick(data: dict, keys: tuple) -> dict:
    return {key: data[key] for key in keys if key in data}


def shape_profile(driver: dict) -> dict:
    result = pick(driver, PROFILE_KEYS)
    user = driver.get("user")
    if isinstance(user, dict):
        result["user"] = pick(user, USER_KEYS)
    return result


def shape_vehicle_summary(vehicle: dict) -> dict:
    result = pick(vehicle, VEHICLE_SUMMARY_KEYS)
    result["type"] = _to_readable(result["type"], VEHICLE_TYPE_DICT)
    result["status"] = _to_readable(result["status"], VEHICLE_STATUS_DICT)
    return result


def shape_vehicle(vehicle: dict) -> dict:
    result = pick(vehicle, VEHICLE_KEYS)
    result["type"] = _to_readable(result["type"], VEHICLE_TYPE_DICT)
    result["status"] = _to_readable(result["status"], VEHICLE_STATUS_DICT)
    return result


def shape_trip_detail(trip: dict) -> dict:
    result = pick(trip, TRIP_KEYS)
    result["status"] = _to_readable(result["status"], TRIP_STATUS_DICT)
    for key in ("origin", "destination"):
        place = trip.get(key)
        if isinstance(place, dict):
            result[key] = pick(place, PLACE_KEYS)
    vehicle = trip.get("vehicle")
    if isinstance(vehicle, dict):
        result["vehicle"] = shape_vehicle_summary(vehicle)
    return result


def shape_incident(incident: dict) -> dict:
    info = incident.get("info") or {}
    result = {
        "incident_id": incident.get("incident_id"),
        "trip_id": incident.get("trip_id"),
        #"code": info.get("code"),
        "type": info.get("description"),
        "category": _to_readable(info.get("category"), EVENT_CATEGORY_DICT),
        "severity": _to_readable(info.get("severity"), SEVERITY_LEVEL_DICT),
        "priority": _to_readable(incident.get("priority"), PRIORITY_LEVEL_DICT),
        "status": _to_readable(incident.get("status"), INCIDENT_STATUS_DICT),
        "description": incident.get("description"),
        "related_incident_id": incident.get("related_incident_id"),
        "registered_at": incident.get("registered_at"),
        "reviewed_at": incident.get("reviewed_at"),
        "closed_at": incident.get("closed_at"),
    }
    geojson = incident.get("geojson")
    if isinstance(geojson, dict) and geojson.get("coordinates"):
        longitude, latitude = geojson["coordinates"][:2]
        result["location"] = {"latitude": latitude, "longitude": longitude}
    return result


def shape_service(service: dict) -> dict:
    result = pick(service, SERVICE_KEYS)
    result["status"] = _to_readable(result["status"], VEHICLE_SERVICE_STATUS_DICT)
    return result

def shape_code(code: dict) -> dict:
    result = pick(code, CODE_KEYS)
    result["category"] = _to_readable(result["category"], EVENT_CATEGORY_DICT)
    result["severity"] = _to_readable(result["severity"], SEVERITY_LEVEL_DICT)
    return result

def shape_list(result: ApiResult, shaper: Callable[[dict], dict]) -> dict[str, Any]:
    items = [shaper(item) for item in (result.data or [])]
    total = result.total if result.total is not None else len(items)
    return {"total": total, "count": len(items), "items": items}

def shape_media(media: dict) -> dict:
    result = pick(media, ("file_id", "incident_id", "type", "uploaded_at"))
    result["type"] = _to_readable(result["type"], MEDIA_TYPE_DICT),
    return result
