# Primer commit de la rama: API, datos de ejemplo y servidor MCP

Este documento resume lo que incluye la rama, explica cómo **configurar y levantar el servidor MCP** y reúne las **observaciones que el equipo debe revisar antes de integrar**.

## Contenido

1. [Resumen](#1-resumen)
2. [Servidor MCP](#2-servidor-mcp)
3. [Cambios en la API](#3-cambios-en-la-api)
4. [Base de datos](#4-base-de-datos)
5. [Datos de ejemplo](#5-datos-de-ejemplo)
6. [Observaciones para el equipo](#6-observaciones-para-el-equipo)
7. [Solo en el entorno local](#7-solo-en-el-entorno-local)

---

## 1. Resumen

| Área | Qué incluye |
| --- | --- |
| API REST | Routers de alertas, dispositivos, servicios, viajes e incidentes; utilidades compartidas; acceso del bot con alcance por conductor; `GET /drivers/me` |
| Seguridad | Correcciones en `api/v1/dependencies.py` (clave del bot y esquema OAuth opcional) |
| Base de datos | `drivers.telegram_user_id` pasa a `BIGINT` único (migración `668a4c7a5845`) |
| Datos de ejemplo | Paquete `db/sample_data/` con su propio `README.md` |
| Servidor MCP | `workers/mcp_server/` con 11 herramientas para el agente |

---

## 2. Servidor MCP

Servidor que permite al agente (PydanticAI) consultar y registrar información de un conductor **en nombre de su usuario de Telegram**. Cada herramienta recibe el identificador de Telegram y llama a la API con los encabezados `X-Bot-API-Key` y `X-Telegram-User-Id`; la API resuelve al usuario del conductor y aplica las reglas de alcance.

### 2.1 Requisitos

- Python 3.10 o superior.
- API en marcha (por defecto en `http://127.0.0.1:8000`).
- Un conductor vinculado a Telegram. Con los datos de ejemplo: `Panky` → `5123456789` y `jmedina` → `5987654321`.
- `X_BOT_API_KEY` configurada en el `.env` con la clave real (la misma que usa la API).

### 2.2 Instalación

El servidor usa el **SDK oficial de MCP en su versión 2** (`mcp>=2,<3`). Esta versión eliminó `mcp.server.fastmcp`: la clase ahora se llama `MCPServer` y está en `mcp.server.mcpserver`. Muchos ejemplos en internet siguen usando la forma antigua y fallan con `ModuleNotFoundError`.

```powershell
pip install "mcp>=2,<3"
pip freeze | findstr /i "^mcp"
```

Agrega a `requirements.txt` las líneas que aparezcan (`mcp` y `mcp-types`) con su versión exacta. Si el agente comparte este entorno virtual y `pip` avisa de un conflicto de versiones, hay que separar los entornos.

### 2.3 Configuración

Variables del `.env` (agrégalas también a `template.env`):

| Variable | Valor por defecto | Descripción |
| --- | --- | --- |
| `X_BOT_API_KEY` | (obligatoria) | Clave de API del bot; la misma que valida la API |
| `MCP_API_HOST` | `http://127.0.0.1:8000` | Dirección de la API |
| `MCP_SERVER_HOST` | `127.0.0.1` | Dirección donde escucha el servidor MCP |
| `MCP_SERVER_PORT` | `8765` | Puerto del servidor MCP |
| `MCP_REQUEST_TIMEOUT_SECONDS` | `15` | Tiempo máximo de cada llamada a la API |
| `MCP_MEDIA_DIR` | (vacía) | Carpeta compartida con el bot para las evidencias |
| `MCP_MAX_FILE_MB` | `5` | Tamaño máximo de una evidencia (igual que la API) |

Ejemplo:

```dotenv
# MCP Server
MCP_API_HOST = "http://127.0.0.1:8000"
MCP_SERVER_HOST = "127.0.0.1"
MCP_SERVER_PORT = 8765
MCP_MEDIA_DIR = "media_inbox"
MCP_MAX_FILE_MB = 5
```

Las rutas relativas se calculan desde la carpeta en la que se ejecuta el servidor, así que debe arrancar siempre desde la **raíz del proyecto**. En Windows, si usas una ruta absoluta, escribe barras normales (`"C:/ruta/media_inbox"`).

### 2.4 Carpeta de evidencias

El bot guarda en `MCP_MEDIA_DIR` los archivos que recibe de Telegram y le pasa a la herramienta solo el **nombre** del archivo.

```powershell
mkdir media_inbox
```

Agrega `media_inbox/` al `.gitignore`. El MCP **no borra** los archivos: el bot debe usar nombres únicos y limpiar los que ya subió.

### 2.5 Levantarlo

Desde la raíz del proyecto:

```powershell
python -m workers.mcp_server.server
```

Debe mostrar `MCP Server started on http://127.0.0.1:8765/mcp` y quedar escuchando. El servidor **no se recarga solo**: reinícialo tras cada cambio. Si falla un reinicio con un error de puerto ocupado, hay un proceso anterior vivo:

```powershell
Get-NetTCPConnection -LocalPort 8765 -State Listen | Select-Object OwningProcess
Stop-Process -Id <PID> -Force
```

### 2.6 Probarlo

**Capa de la API, sin MCP** (debe imprimir el perfil de Panky):

```powershell
python -c "import asyncio; from workers.mcp_server.client import api_request; print(asyncio.run(api_request('GET', '/drivers/me', 5123456789)).data)"
```

**Con el inspector de MCP** (requiere Node.js): `npx @modelcontextprotocol/inspector`, transporte "Streamable HTTP", URL `http://127.0.0.1:8765/mcp`.

Secuencia sugerida con `telegram_user_id = 5123456789`:

1. `list_my_trips` con `status = ON_ROUTE` → copia el `trip_id`.
2. `list_incident_codes` → elige un código (por ejemplo `IN_HVY_TRAFF`).
3. `create_incident` con ese viaje, el código, una descripción, `latitude = 32.53` y `longitude = -117.02`.
4. `update_incident` con el `incident_id` obtenido y un comentario.
5. Copia una foto pequeña a `media_inbox/evidencia.jpg` y llama a `upload_incident_media`.
6. `update_trip_status` con `STOPPED` y luego `ON_ROUTE`, para dejar el viaje como estaba.

### 2.7 Conectar el agente

- Transporte: **Streamable HTTP**, URL `http://127.0.0.1:8765/mcp`.
- Todas las herramientas reciben `telegram_user_id`. **El agente debe sobrescribirlo con el ID real del mensaje** y no confiar en lo que escriba el modelo. En PydanticAI se puede hacer con el callback `process_tool_call` del cliente MCP:

```python
async def inject_telegram_id(
    ctx: RunContext[Deps], call_tool: CallToolFunc, name: str, tool_args: dict[str, Any],
) -> ToolResult:
    tool_args["telegram_user_id"] = ctx.deps.telegram_user_id  # sobrescribe lo que escriba el modelo
    return await call_tool(name, tool_args)
```

Los nombres exactos de las clases varían entre versiones de PydanticAI (`MCPToolset` en la documentación actual; `MCPServerStreamableHTTP` en versiones anteriores): confirma con la versión instalada.

### 2.8 Herramientas

| Herramienta | Parámetros (además de `telegram_user_id`) | Llama a |
| --- | --- | --- |
| `get_my_profile` | — | `GET /drivers/me` |
| `list_my_trips` | `status`, `from_date`, `to_date`, `limit`, `offset` | `GET /trips/` |
| `get_trip` | `trip_id` | `GET /trips/{id}` |
| `get_trip_vehicle` | `trip_id` | `GET /trips/{id}` (campo `vehicle`) |
| `list_incidents` | `trip_id`, `reported_by_me`, `status`, `limit`, `offset` | `GET /incidents/` |
| `list_vehicle_services` | `vehicle_id`, `status`, `limit`, `offset` | `GET /vehicle_services/` |
| `list_incident_codes` | `category` | `GET /codes/` (tipo `INCIDENT`, habilitados) |
| `update_trip_status` | `trip_id`, `status` | `PUT /trips/{id}` solo con `status` |
| `create_incident` | `trip_id`, `code`, `description`, `comments`, `latitude`, `longitude`, `related_incident_id` | `POST /incidents/` |
| `update_incident` | `incident_id`, `code`, `description`, `comments` | `PUT /incidents/{id}` |
| `upload_incident_media` | `incident_id`, `file_name` | `GET /incidents/{id}` y `POST /incident_media/` |

Las listas devuelven `total`, `count` e `items` (máximo 25 por llamada). Las respuestas son compactas: no incluyen correos ni teléfonos de otros usuarios.

### 2.9 Estructura

| Archivo | Responsabilidad |
| --- | --- |
| `config.py` | Ajustes propios (no importa `core.config`, así que no necesita credenciales de base de datos ni de S3) |
| `schemas.py` | Tipos y validaciones de los parámetros de las herramientas |
| `client.py` | Cliente HTTP hacia la API con los encabezados del bot y errores traducidos al español |
| `utils.py` | Formato compacto de las respuestas |
| `media.py` | Validación y preparación de las evidencias |
| `server.py` | Definición de las herramientas y arranque |

### 2.10 Errores frecuentes

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| `ModuleNotFoundError: mcp.server.fastmcp` | Código o ejemplo de la versión 1 del SDK | Usar `mcp.server.mcpserver` (`MCPServer`) |
| 404 en `list_incident_codes` | `CODES_PATH` incorrecta | Debe ser **relativa a `/api/v1`**: `"/codes/"` |
| "El servidor MCP no pudo autenticarse..." (401) | `X_BOT_API_KEY` incorrecta o `verify_bot` sin corregir | Revisar la clave y la corrección de `verify_bot` |
| "Esta cuenta de Telegram no está vinculada..." (403) | El ID no está vinculado a ningún conductor | Vincular con `PUT /api/v1/link_bot/` o usar los datos de ejemplo |
| "La carga de evidencias no está configurada..." | Falta `MCP_MEDIA_DIR` | Definirla en el `.env` y reiniciar |
| Cambios que no surten efecto | Sigue vivo un servidor anterior | Detener el proceso del puerto 8765 y reiniciar |

---

## 3. Cambios en la API

### 3.1 Utilidades compartidas (`api/v1/common.py`)

- `PaginationDep` (`limit`, `offset`) y `paginate()`: el total va en el encabezado `X-Total-Count`.
- `get_or_404`, `apply_update` (rechaza `null` explícitos con 422) y `commit_or_409`.
- `is_driver` y `get_driver_profile`: base de las reglas de alcance del conductor.

### 3.2 Routers

| Recurso | Archivo | Notas |
| --- | --- | --- |
| Alertas de usuario | `alert_api.py` | `GET`, `PUT`, `DELETE`; solo el propietario accede a sus alertas |
| Dispositivos | `vehicle_device_api.py` | El `POST` crea el dispositivo con `is_active = false` |
| Servicios de vehículo | `vehicle_service_api.py` | `created_by_id` en el `POST`; `authorized_by_id` al pasar a `COMPLETED` |
| Viajes | `trip_api.py` | `started_at` al pasar a `ON_ROUTE`; `finished_at` al pasar a `FINISHED`, `CANCELLED` o `ABORTED` |
| Incidentes | `incident_api.py` | `created_by_id` en el `POST`; `reviewed_by_id` en cada `PUT`; `reviewed_at` y `closed_at` por cambio de estado |
| Catálogo de códigos | `event_code_api.py` | Registrado en `/api/v1/codes` |

### 3.3 Reglas comunes

- Listados paginados, con filtros y rangos de fechas, del más reciente al más antiguo.
- Referencias validadas antes de guardar, con 404 específicos.
- Los campos de auditoría salen siempre del usuario autenticado; no se aceptan en las peticiones.
- Las marcas de estado se asignan una sola vez y no se borran si el registro se reabre.
- Incidentes: el código debe ser de tipo `INCIDENT` o `BOTH` y estar habilitado.
- Viajes: `arrive_date` no puede ser anterior a `departure_date`.

### 3.4 Acceso del bot y alcance del conductor

Usan `get_web_or_bot_user` (JWT o claves del bot): `GET /drivers/me`, `GET` y `PUT` de viajes, los cuatro endpoints de incidentes, el `GET` de servicios y el `GET` del catálogo de códigos.

Si el usuario tiene rol de conductor:

- **Viajes:** solo ve y actualiza los suyos; únicamente puede cambiar `status`, dentro de un conjunto de estados permitidos (`DRIVER_ALLOWED_STATUSES`), y no sobre viajes cerrados.
- **Incidentes:** solo ve los de sus viajes; solo crea incidentes abiertos en sus viajes; solo edita los suyos (`code`, `description`, `comments`) y no los cerrados.
- **Servicios:** solo los de vehículos de sus viajes.
- Los recursos ajenos responden 404, no 403, para no revelar que existen.

### 3.5 Correcciones en `api/v1/dependencies.py`

- `verify_bot` estaba invertido: le faltaba un `not` antes de `secrets.compare_digest`, así que rechazaba la clave correcta y aceptaba cualquier incorrecta.
- Nuevo `oauth2_scheme_optional` (`auto_error=False`) para las dependencias que aceptan JWT o API key; sin él, las peticiones del bot recibían 401 antes de ejecutarse.
- `get_user_from_telegram_id` convierte el encabezado a entero (400 si no es numérico) y **verifica** el rol en lugar de modificar `user.role`.

---

## 4. Base de datos

- Migración `668a4c7a5845`: `drivers.telegram_user_id` pasa de `INTEGER` a `BIGINT` y se vuelve único (`drivers_telegram_user_id_key`). Los IDs de Telegram actuales superan los 32 bits. Modelo `Driver` actualizado.
- Ejecutarla con la API detenida: `alembic upgrade head`.

---

## 5. Datos de ejemplo

El paquete `db/sample_data/` genera datos coherentes de Tijuana (usuarios, conductores, vehículos, viajes, posiciones, incidentes y eventos). Se ejecuta con `python -m db.sample_data --reset`, y su documentación está en `db/sample_data/README.md`.

- Cuentas: `Danny` (administrador, contraseña `admin123`) y `Panky` (conductor, `Panky123`); el resto usa `Test1234`.
- IDs de Telegram de prueba: `Panky` → `5123456789` y `jmedina` → `5987654321` (`TELEGRAM_IDS` en `users.py`).
- Carga los códigos oficiales con `seed_catalog()` de `db/seed.py`.
- La carpeta **no puede llamarse `db/seed/`**, porque chocaría con `db/seed.py`.

---

## 6. Observaciones para el equipo

### Seguridad

1. **El servidor MCP confía en el `telegram_user_id` que recibe.** El agente debe sobrescribirlo con el ID real del mensaje (sección 2.7); si lo rellena el modelo, una inyección de instrucciones podría suplantar a otro conductor.
2. **No hay autenticación entre el agente y el servidor MCP.** Por eso escucha solo en `127.0.0.1`: quien llegue a su puerto puede actuar como cualquier conductor vinculado, porque el MCP guarda la clave del bot. No lo expongas a la red.
3. **`verify_bot` estaba invertido** (sección 3.5). Conviene revisar esa corrección con cuidado en la integración.

### Integración

4. **Migración compartida.** La del `BIGINT` cambia el esquema; si alguien genera otra migración al mismo tiempo, Alembic tendrá dos cabezas que habrá que fusionar.
5. **SDK de MCP.** Fijar la versión exacta en `requirements.txt` y recordar que es la 2.x (sección 2.2).
6. **Estados que puede asignar un conductor.** Están en `DRIVER_ALLOWED_STATUSES` (`trip_api.py`) y en `DriverTripStatusName` (`workers/mcp_server/schemas.py`); si cambian, hay que actualizar ambos.
7. **Documentación de la API.** Los endpoints `/codes/incidents` y `/codes/events` quedaron reemplazados por uno unificado, y falta actualizarla.

### Evidencias multimedia

8. **El MCP solo acepta nombres de archivo simples** dentro de `MCP_MEDIA_DIR` (sin rutas, URLs ni enlaces simbólicos hacia fuera) y comprueba que la incidencia sea del conductor antes de subir.
9. **`POST /incident_media/` no comprueba que el incidente sea del conductor**; hoy lo compensa el MCP, pero conviene corregirlo en la API.
10. **`file_metadata` como campo `Form` de tipo `dict`** probablemente falle con 422; el MCP no lo envía.
11. **La extensión debe coincidir exactamente con el tipo** (`image/jpeg` exige `.jpg`); el MCP normaliza `.jpeg` a `.jpg`.
12. **Límite de 5 MB.** Deja fuera muchos videos de Telegram (los bots pueden descargar hasta 20 MB); decidir si es intencional.

### Pendientes y puntos por revisar

13. **Consumidor MQTT.** `consumer.py` envía los incidentes a `POST /api/v1/incidents/` con la clave del consumidor, pero ese endpoint solo acepta JWT o bot, así que recibe 401. Existe `get_user_or_service`, pensado para este caso. Hay que decidir si el módulo del vehículo debe poder crear incidentes por MQTT.
14. **Mensajes de error del MCP.** Con el SDK 2.x, solo los errores que heredan de `ToolError` llegan al agente con su texto; `ApiError` ya hereda de él. Falta confirmar con un UUID válido que no exista (un UUID mal formado solo muestra el error de validación del SDK).
15. **No hay pruebas automáticas del servidor MCP todavía.**
16. **Migración `58826d3f0f0e`.** Agrega columnas `NOT NULL` sin valor por defecto (falla con filas existentes) y su `downgrade` recrea `eventcategory` con las etiquetas de `eventtype`.
17. **Filtro de Alembic.** Conviene que `alembic/env.py` ignore `spatial_ref_sys`, `topology` y `layer` (tablas de PostGIS) con `include_object`, para que las migraciones autogeneradas no intenten eliminarlas.
18. **Erratas en el catálogo de códigos.** `VE_SHOCK_DET` ("level"), `VE_DATA_REST` (falta "restaurada"), `IN_CAR_ACCNT` ("vehícular") e `IN_BRK_ISSUE` ("Falla crítico").

---

## 7. Solo en el entorno local

Estos ajustes no deben subirse al repositorio:

- `DATABASE_URL` con `127.0.0.1` y `connect_timeout` en el `.env`, por un problema de red con `localhost` en Windows.
- La carpeta `media_inbox/` y su contenido.
