from uuid import UUID
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, contains_eager
from sqlmodel import Session, select, delete

from api.v1.common import (
    PaginationDep,
    apply_update,
    commit_or_409,
    get_or_404,
    paginate
)
from api.v1.dependencies import get_current_user, get_web_or_bot_user
from db.database import get_session
from models import Driver, User, UserRole, LicenseClass
from schemas.driver import (
    DriverCreate,
    DriverUpdate,
    DriverResponse
)

from api.v1.dependencies import get_current_user, verify_bot
from db.database import get_session
from models import Driver, User, UserRole, LinkingToken
from schemas.driver import DriverResponse, Redeem, LinkCreateResponse

router = APIRouter()

CONFLICT_DETAIL = "The driver could not be saved due to a conflicting or invalid reference"

@router.post(
    "/",
    response_model=DriverResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar conductor",
    description="Crea un perfil de conductor para un usuario existente cuyo rol sea DRIVER.",
)
def register_driver(
    driver_data: DriverCreate,
    session: Session = Depends(get_session),
    _current_user: User = Depends(get_current_user),
) -> Driver:
    user = get_or_404(session, User, driver_data.user_id, "User")
    if user.role != UserRole.driver:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User must be registered as driver",
        )

    data = driver_data.model_dump(exclude_none=True)
    driver = Driver(**data)

    session.add(driver)
    commit_or_409(session, CONFLICT_DETAIL)
    session.refresh(driver)
    return driver

@router.get(
    "/",
    response_model=list[DriverResponse],
    summary="Listar conductores",
    description="Devuelve conductores paginados; permite filtrar por usuario, clase de licencia y estados.",
)
def get_drivers(
    response: Response,
    page: PaginationDep,
    user_id: Optional[UUID] = Query(default=None, description="Filtra por UUID del usuario asociado."),
    license_class: Optional[LicenseClass] = Query(default=None, description="Filtra por clase de licencia."),
    is_active: Optional[bool] = Query(default=None, description="Filtra por estado activo del perfil."),
    is_enabled: Optional[bool] = Query(default=None, description="Filtra por habilitación del conductor."),
    session: Session = Depends(get_session),
    _current_user: User = Depends(get_current_user),
) -> list[Driver]:
    statement = select(Driver)

    if user_id is not None:
        statement = statement.where(Driver.user_id == user_id)
    if license_class is not None:
        statement = statement.where(Driver.license_class == license_class)
    if is_active is not None:
        statement = statement.where(Driver.is_active == is_active)
    if is_enabled is not None:
        statement = statement.where(Driver.is_enabled == is_enabled)

    statement = statement \
        .outerjoin(Driver.user) \
        .options(contains_eager(Driver.user)) \
        .order_by(
            func.lower(User.first_name).asc(),
            func.lower(User.last_name).asc().nulls_last(),
        )

    return paginate(session, statement, page, response)

@router.get(
    "/me",
    response_model=DriverResponse,
    summary="Consultar mi perfil de conductor",
    description="Devuelve el perfil del conductor autenticado, con el resumen de su usuario.",
)
def get_my_driver(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_web_or_bot_user),
) -> Driver:
    statement = (
        select(Driver)
        .where(Driver.user_id == current_user.user_id)
        .options(joinedload(Driver.user))  # type: ignore
    )
    driver = session.exec(statement).first()
    if driver is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "User is not registered as driver")
    return driver

@router.get(
    "/{driver_id}",
    response_model=DriverResponse,
    summary="Consultar conductor",
    description="Obtiene un perfil de conductor y el resumen del usuario asociado por UUID.",
)
def get_driver(
    driver_id: Annotated[UUID, Path(description="UUID del perfil de conductor.")],
    session: Session = Depends(get_session),
    _current_user: User = Depends(get_current_user),
) -> Driver:
    statement = (
        select(Driver)
            .where(Driver.driver_id == driver_id)
            .options(joinedload(Driver.user))  # type: ignore
    )

    driver = session.exec(statement).first()

    if driver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver not found",
        )
    return driver

@router.put(
    "/{driver_id}",
    response_model=DriverResponse,
    summary="Actualizar conductor",
    description="Actualiza los datos de licencia o la habilitación del conductor.",
)
def update_driver(
    driver_id: Annotated[UUID, Path(description="UUID del perfil de conductor que se desea actualizar.")],
    driver_data: DriverUpdate,
    session: Session = Depends(get_session),
    _current_user: User = Depends(get_current_user),
) -> Driver:
    driver = get_or_404(session, Driver, driver_id, "Driver")

    apply_update(driver, driver_data)
    session.add(driver)
    commit_or_409(session, CONFLICT_DETAIL)
    session.refresh(driver)
    return driver

@router.post(
    "/create_link",
    response_model=LinkCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear token de vinculación",
    description="Emite para el conductor autenticado un token temporal y la URL para iniciar la vinculación con Telegram.",
)
def create_link(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
) -> LinkingToken:
    driver = session.exec(
        select(Driver).where(Driver.user_id == current_user.user_id)
    ).first()

    if current_user.role != UserRole.driver or driver is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User must be registered as driver",
        )

    if driver.telegram_user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Driver must remove linked account before",
        )

    token = LinkingToken(driver_id=driver.driver_id)
    session.add(token)

    try:
        session.commit()
    except IntegrityError as e:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot create linking token: {e}",
        ) from None

    session.refresh(token)
    return token

@router.post(
    "/redeem_link",
    response_model=DriverResponse,
    summary="Vincular cuenta de Telegram",
    description="Canjea un token de vinculación vigente y guarda el identificador de Telegram en el perfil del conductor.",
    dependencies=[Depends(verify_bot)]
)
def redeem_link(
    user_data: Redeem,
    session: Session = Depends(get_session)
) -> Driver:
    linking_token = session.get(LinkingToken, user_data.token)

    if linking_token is None or not linking_token.is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Linking token invalid or expired",
        )

    driver = session.get(Driver, linking_token.driver_id)
    if driver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver not found",
        )

    driver.telegram_user_id = user_data.telegram_user_id

    session.add(driver)
    session.exec(
        delete(LinkingToken).where(LinkingToken.driver_id == driver.driver_id) # type: ignore
    )

    try:
        session.commit()
    except IntegrityError as e:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot link Telegram user with the driver",
        ) from None

    session.refresh(driver)
    return driver

@router.delete(
    "/reset_link",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Restablecer vinculación con cuenta de Telegram",
    description="Elimina el identificador de Telegram asociado al perfil del conductor e invalida cualquier link generado."
)
def reset_link(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
) -> None:
    driver = session.exec(
        select(Driver).where(Driver.user_id == current_user.user_id)
    ).first()

    if current_user.role != UserRole.driver or driver is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User must be registered as driver",
        )

    driver.telegram_user_id = None
    session.add(driver)
    session.exec(
        delete(LinkingToken).where(LinkingToken.driver_id == driver.driver_id) # type: ignore
    )

    try:
        session.commit()
    except IntegrityError as e:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot reset driver account",
        ) from None
