import asyncio
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from aiohttp import FormData

from .client import ApiError
from .config import settings

# extensión -> (tipo MIME, extensión que exige la API, tipo de evidencia)
FILE_TYPES = {
    ".jpg": ("image/jpeg", ".jpg", "IMAGE"),
    ".jpeg": ("image/jpeg", ".jpg", "IMAGE"),
    ".png": ("image/png", ".png", "IMAGE"),
    ".webp": ("image/webp", ".webp", "IMAGE"),
    ".mp4": ("video/mp4", ".mp4", "VIDEO"),
    ".webm": ("video/webm", ".webm", "VIDEO"),
    ".avi": ("video/x-msvideo", ".avi", "VIDEO"),
}


@dataclass
class PreparedFile:
    content: bytes
    filename: str
    content_type: str
    media_type: str


async def prepare_file(file_name: str) -> PreparedFile:
    """Valida y lee un archivo de la carpeta compartida de evidencias."""
    media_dir = settings.MCP_MEDIA_DIR
    if media_dir is None:
        raise ApiError(503, "La carga de evidencias no está configurada en el servidor MCP.")

    # Solo nombres de archivo simples: sin rutas ni carpetas
    if not file_name or file_name in (".", "..") or Path(file_name).name != file_name:
        raise ApiError(
            422, "El nombre del archivo no es válido: debe ser solo el nombre, sin carpetas."
        )

    base = media_dir.resolve()
    path = base / file_name

    suffix = path.suffix.lower()
    if suffix not in FILE_TYPES:
        allowed = ", ".join(sorted(FILE_TYPES))
        raise ApiError(
            415, f"Formato no permitido ({suffix or 'sin extensión'}). Formatos válidos: {allowed}."
        )

    # Rechaza también enlaces simbólicos que apunten fuera de la carpeta
    if not path.is_file() or path.resolve().parent != base:
        raise ApiError(404, "No se encontró el archivo en la carpeta de evidencias.")

    size = path.stat().st_size
    if size == 0:
        raise ApiError(422, "El archivo está vacío.")
    if size > settings.MCP_MAX_FILE_MB * 1024 * 1024:
        raise ApiError(
            413,
            f"El archivo pesa {size / 1024 / 1024:.1f} MB y el máximo permitido es "
            f"{settings.MCP_MAX_FILE_MB} MB.",
        )

    content = await asyncio.to_thread(path.read_bytes)
    content_type, expected_suffix, media_type = FILE_TYPES[suffix]
    return PreparedFile(
        content=content,
        filename=f"{path.stem}{expected_suffix}",  # la API exige la extensión exacta del tipo
        content_type=content_type,
        media_type=media_type,
    )


def build_form(incident_id: UUID, prepared: PreparedFile) -> FormData:
    form = FormData()
    form.add_field("incident_id", str(incident_id))
    form.add_field("type", prepared.media_type)
    form.add_field(
        "file",
        prepared.content,
        filename=prepared.filename,
        content_type=prepared.content_type,
    )
    return form