from datetime import datetime, timezone
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from geoalchemy2.elements import WKTElement
from sqlalchemy.orm import joinedload
from sqlmodel import Session, col, select

from api.v1.common import (
    PaginationDep,
    apply_update,
    commit_or_409,
    get_or_404,
    paginate,
    get_driver_profile,
    is_driver,
)
from api.v1.dependencies import get_current_user, get_web_or_bot_user
from db.database import get_session
from models import (
    Incident,
    EventCode,
    EventType,
    Trip,
    User,
    IncidentStatus,
    PriorityLevel,
)
from schemas.incident import (
    IncidentCreate,
    IncidentResponse,
    IncidentResponseExtended,
    IncidentUpdate,
)

router = APIRouter()

CONFLICT_DETAIL = "The incident could not be saved due to a conflicting or invalid reference"
CLOSING_STATUSES = {IncidentStatus.closed, IncidentStatus.discarded}
DRIVER_EDITABLE_FIELDS = {"code", "description", "comments"}

def _get_incident_code(session: Session, code: str) -> EventCode:
    event_code = get_or_404(session, EventCode, code, "Incident code")
    if event_code.type not in (EventType.incident, EventType.both) or not event_code.is_enabled:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "The code is not an enabled incident code"
        )
    return event_code


def _stamp_status_timestamps(
    incident: Incident, previous_status: Optional[IncidentStatus]
) -> None:
    if incident.status == previous_status:
        return

    now = datetime.now(timezone.utc)
    if incident.status != IncidentStatus.open and incident.reviewed_at is None:
        incident.reviewed_at = now
    if incident.status in CLOSING_STATUSES and incident.closed_at is None:
        incident.closed_at = now


@router.post(
    "/",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar incidente",
    description="Crea un incidente asociado a un viaje y a un código del catálogo; permite enviar coordenadas GPS.",
)
def register_incident(
    incident_data: IncidentCreate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_web_or_bot_user),
) -> Incident:
    trip = get_or_404(session, Trip, incident_data.trip_id, "Trip")
    related = None
    if incident_data.related_incident_id is not None:
        related = get_or_404(session, Incident, incident_data.related_incident_id, "Related incident")

    if is_driver(current_user):
        driver = get_driver_profile(session, current_user)
        if trip.driver_id != driver.driver_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")
        if incident_data.status not in (None, IncidentStatus.open):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Drivers can only register open incidents")
        if related is not None and related.trip_id != trip.trip_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "The related incident must belong to the same trip"
            )

    _get_incident_code(session, incident_data.code)

    data = incident_data.model_dump(
        exclude={"latitude", "longitude", "has_position"},
        exclude_none=True,
    )
    if incident_data.has_position:
        data["position"] = WKTElement(
            f"POINT({incident_data.longitude} {incident_data.latitude})",
            srid=4326,
        )

    incident = Incident(**data, created_by_id=current_user.user_id)

    _stamp_status_timestamps(incident, None)
    if incident.reviewed_at is not None:
        incident.reviewed_by_id = current_user.user_id

    session.add(incident)
    commit_or_409(session, CONFLICT_DETAIL)
    session.refresh(incident)
    return incident


@router.get(
    "/",
    response_model=list[IncidentResponse],
    summary="Listar incidentes",
    description="Devuelve incidentes paginados con filtros por viaje, código, estado, prioridad, responsables e intervalo de fechas.",
)
def get_incidents(
    response: Response,
    page: PaginationDep,
    trip_id: Optional[UUID] = Query(default=None, description="Filtra por UUID del viaje."),
    code: Optional[str] = Query(default=None, description="Filtra por código de incidente."),
    incident_status: Optional[IncidentStatus] = Query(default=None, alias="status", description="Filtra por estado del incidente."),
    priority: Optional[PriorityLevel] = Query(default=None, description="Filtra por prioridad LOW, MEDIUM o HIGH."),
    created_by_id: Optional[UUID] = Query(default=None, description="Filtra por UUID del usuario creador."),
    reviewed_by_id: Optional[UUID] = Query(default=None, description="Filtra por UUID del usuario revisor."),
    from_date: Optional[datetime] = Query(default=None, description="Fecha y hora mínima de registro, inclusive."),
    to_date: Optional[datetime] = Query(default=None, description="Fecha y hora máxima de registro, inclusive."),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_web_or_bot_user),
) -> list[Incident]:
    statement = select(Incident)

    if is_driver(current_user):
        driver = get_driver_profile(session, current_user)
        statement = statement.where(
            col(Incident.trip_id).in_(select(Trip.trip_id).where(Trip.driver_id == driver.driver_id))
        )

    if trip_id is not None:
        statement = statement.where(Incident.trip_id == trip_id)
    if code is not None:
        statement = statement.where(Incident.code == code)
    if incident_status is not None:
        statement = statement.where(Incident.status == incident_status)
    if priority is not None:
        statement = statement.where(Incident.priority == priority)
    if created_by_id is not None:
        statement = statement.where(Incident.created_by_id == created_by_id)
    if reviewed_by_id is not None:
        statement = statement.where(Incident.reviewed_by_id == reviewed_by_id)
    if from_date is not None:
        statement = statement.where(Incident.registered_at >= from_date)
    if to_date is not None:
        statement = statement.where(Incident.registered_at <= to_date)

    statement = statement.order_by(col(Incident.registered_at).desc())
    return paginate(session, statement, page, response)


@router.get(
    "/{incident_id}",
    response_model=IncidentResponseExtended,
    summary="Consultar incidente",
    description="Obtiene el detalle del incidente, viaje relacionado, responsables y archivos multimedia.",
)
def get_incident(
    incident_id: Annotated[UUID, Path(description="UUID del incidente.")],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_web_or_bot_user),
) -> Incident:
    statement = (
        select(Incident)
        .where(Incident.incident_id == incident_id)
        .options(
            joinedload(Incident.info),
            joinedload(Incident.trip),
            joinedload(Incident.created_by),
            joinedload(Incident.reviewed_by),
            joinedload(Incident.media_files),
        )
    )

    incident = session.exec(statement).first()

    if incident is not None and is_driver(current_user):
        driver = get_driver_profile(session, current_user)
        if incident.trip.driver_id != driver.driver_id:
            incident = None

    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    return incident


@router.put(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Actualizar incidente",
    description="Actualiza los datos del incidente, establece al usuario autenticado como revisor y actualiza marcas de estado.",
)
def update_incident(
    incident_id: Annotated[UUID, Path(description="UUID del incidente que se desea actualizar.")],
    incident_data: IncidentUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_web_or_bot_user),
) -> Incident:
    incident = get_or_404(session, Incident, incident_id, "Incident")

    if is_driver(current_user):
        driver = get_driver_profile(session, current_user)
        trip = session.get(Trip, incident.trip_id)
        if (
            incident.created_by_id != current_user.user_id
            or trip is None
            or trip.driver_id != driver.driver_id
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
        if set(incident_data.model_dump(exclude_unset=True)) - DRIVER_EDITABLE_FIELDS:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Drivers can only edit the code, description and comments"
            )
        if incident.status in CLOSING_STATUSES:
            raise HTTPException(status.HTTP_409_CONFLICT, "The incident is already closed")

    if incident_data.code is not None:
        _get_incident_code(session, incident_data.code)
    if incident_data.related_incident_id is not None:
        if incident_data.related_incident_id == incident_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="An incident cannot be related to itself",
            )
        get_or_404(session, Incident, incident_data.related_incident_id, "Related incident")

    previous_status = incident.status
    apply_update(incident, incident_data)
    _stamp_status_timestamps(incident, previous_status)
    incident.reviewed_by_id = current_user.user_id

    session.add(incident)
    commit_or_409(session, CONFLICT_DETAIL)
    session.refresh(incident)
    return incident