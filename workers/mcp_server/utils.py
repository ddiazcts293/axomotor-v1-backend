from typing import Any, Callable

from .client import ApiResult

PROFILE_KEYS = (
    "driver_id", "user_id", "license_number", "license_class",
    "license_iss_date", "license_exp_date", "is_active", "is_enabled",
)
USER_KEYS = ("first_name", "last_name", "username", "email", "phone_number")
TRIP_KEYS = (
    "trip_id", "vehicle_id", "origin_id", "destination_id", "status",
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


def pick(data: dict, keys: tuple) -> dict:
    return {key: data[key] for key in keys if key in data}


def shape_profile(driver: dict) -> dict:
    result = pick(driver, PROFILE_KEYS)
    user = driver.get("user")
    if isinstance(user, dict):
        result["user"] = pick(user, USER_KEYS)
    return result


def shape_trip(trip: dict) -> dict:
    return pick(trip, TRIP_KEYS)


def shape_trip_detail(trip: dict) -> dict:
    result = pick(trip, TRIP_KEYS)
    for key in ("origin", "destination"):
        place = trip.get(key)
        if isinstance(place, dict):
            result[key] = pick(place, PLACE_KEYS)
    vehicle = trip.get("vehicle")
    if isinstance(vehicle, dict):
        result["vehicle"] = pick(vehicle, VEHICLE_SUMMARY_KEYS)
    return result


def shape_vehicle(vehicle: dict) -> dict:
    return pick(vehicle, VEHICLE_KEYS)


def shape_incident(incident: dict) -> dict:
    info = incident.get("info") or {}
    result = {
        "incident_id": incident.get("incident_id"),
        "trip_id": incident.get("trip_id"),
        "code": info.get("code"),
        "type": info.get("description"),
        "category": info.get("category"),
        "severity": info.get("severity"),
        "priority": incident.get("priority"),
        "status": incident.get("status"),
        "description": incident.get("description"),
        "comments": incident.get("comments"),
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
    return pick(service, SERVICE_KEYS)


def shape_code(code: dict) -> dict:
    return pick(code, CODE_KEYS)


def shape_list(result: ApiResult, shaper: Callable[[dict], dict]) -> dict[str, Any]:
    items = [shaper(item) for item in (result.data or [])]
    total = result.total if result.total is not None else len(items)
    return {"total": total, "count": len(items), "items": items}

def shape_media(media: dict) -> dict:
    return pick(media, ("file_id", "incident_id", "type", "uploaded_at"))