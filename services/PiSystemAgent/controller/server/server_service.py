"""Servicio de comunicación con la API central.

Maneja el registro del robot y el handshake (autenticación).
La comunicación de comandos se hace vía WS directo a la API
(ver strategy/remote/ws_strategy.py).
"""

import asyncio
import secrets
import string
import json
import logging
import time
import uuid
from datetime import datetime
from urllib.parse import urljoin
import requests
from requests.auth import HTTPBasicAuth

from pydantic import TypeAdapter
from pydantic.dataclasses import dataclass

@dataclass(frozen=True)
class RobotIdentity:
    external_identifier: str
    psw: str

@dataclass(frozen=True)
class AccessToken:
    access_token: str
    token_type: str
    scope: str
    expires_in: int


@dataclass(frozen=True)
class RobotCredentials:
    access_token: AccessToken





class ServerServices:
    """Fuente única de identidad y credenciales del robot frente a la API.

    Hay UNA instancia por proceso (se crea en `main.async_main`) compartida por
    `WsStrategy` y el pipeline de video. `authenticate()` serializa con un lock la
    carga/generación de metadata, el registro y el handshake: con dos instancias
    (o sin lock) ambos consumidores registraban a la vez → 500 por UniqueViolation
    en la API, y en una Pi nueva podían generar credenciales distintas.
    """

    base_url: str
    _identity: RobotIdentity | None = None
    credentials: RobotCredentials | None = None

    # Margen antes del vencimiento para considerar el token como vencido.
    _TOKEN_EXPIRY_MARGIN_SECONDS = 30


    def __init__(self, *,
                 base_url: str,
                 metadata_file: str,
                 create_default_config: bool = False):
        if not base_url:
            raise ValueError("base_url es requerido")
        if not metadata_file:
            raise ValueError("metadata_file es requerido")

        self.base_url = base_url
        self.metadata_file = metadata_file
        self._create_default_config = create_default_config
        self.logger = logging.getLogger(__name__)

        self._auth_lock = asyncio.Lock()
        self._config_loaded = False
        self._registered = False
        self._credentials_obtained_at: float | None = None

    def _credentials_are_fresh(self) -> bool:
        if self.credentials is None or self._credentials_obtained_at is None:
            return False
        age = time.monotonic() - self._credentials_obtained_at
        return age < self.credentials.access_token.expires_in - self._TOKEN_EXPIRY_MARGIN_SECONDS

    async def authenticate(self, base_delay: int = 5, max_delay: int = 300) -> RobotCredentials:
        """Devuelve credenciales válidas; hace load_config/registro/handshake una sola vez.

        Los llamadores concurrentes esperan el lock: mientras el robot está pendiente
        de aprobación hay un único loop de reintentos, y al salir los demás reutilizan
        el token si sigue vigente (reconexiones por corte de red no repiten handshake).
        """
        async with self._auth_lock:
            if self._credentials_are_fresh():
                assert self.credentials is not None
                return self.credentials

            if not self._config_loaded:
                await asyncio.to_thread(self.load_config)
                self._config_loaded = True

            if not await self.connect_with_retry(base_delay=base_delay, max_delay=max_delay):
                raise OSError("No se pudo establecer conexión con el servidor.")
            assert self.credentials is not None
            return self.credentials

    def load_config(self) -> None:
        """Carga credenciales desde el archivo de metadata, o genera uno por defecto."""
        if self.load_external_config():
            return

        if self._create_default_config:
            self.create_default_config()
            return

        raise FileNotFoundError(
            f"No se encontró {self.metadata_file} y create_default_config está desactivado"
        )

    def load_external_config(self) -> bool:
        """Intenta cargar credenciales desde el archivo de metadata."""
        try:
            with open(self.metadata_file, 'r', encoding="utf-8") as robot_metadata:
                data = json.load(robot_metadata)
                self._load_config(data)
        except IOError as e:
            self.logger.error("Could not read %s: %s", self.metadata_file, e)
            return False
        return True

    def create_default_config(self) -> None:
        """Genera credenciales nuevas y las guarda en el archivo de metadata."""
        with open(self.metadata_file, 'w', encoding="utf-8") as robot_metadata:
            data: dict = {
                "robot_id": str(uuid.uuid4()),
                "robot_psw": self._create_strong_random_psw(),
                "creation_time": int(datetime.utcnow().timestamp())
            }
            json.dump(data, robot_metadata, indent=4)
            self._load_config(data)

    def _load_config(self, config: dict) -> None:

        self.identity = RobotIdentity(
            external_identifier=config.get("robot_id"),
            psw=config.get("robot_psw"),
        )

    def register(self) -> bool:
        """Registra el robot en el servidor (idempotente)."""
        try:
            response = requests.post(
                urljoin(self.base_url, "register"),
                json=TypeAdapter(RobotIdentity).dump_python(self.identity, mode="json"),
                timeout=10,
            )

            if response.status_code == 200:
                body = response.json()
                self.logger.info(
                    "Registro exitoso. Estado: %s", body.get("status"))
                return True

            self.logger.error(
                "Registro fallido. Status: %s, Body: %s",
                response.status_code, response.text)
            return False
        except requests.exceptions.RequestException as e:
            self.logger.error("Error en registro: %s", e)
            return False

    def connect(self) -> int:
        """Intenta handshake con el servidor. Retorna el status code HTTP."""
        try:
            response = requests.post(
                urljoin(self.base_url, "handshake"),
                timeout=10,
                auth=HTTPBasicAuth(self.identity.external_identifier, self.identity.psw),
            )
        except requests.exceptions.RequestException as e:
            self.logger.error("Error de conexion en handshake: %s", e)
            return 0

        if response.status_code != 200:
            self.logger.error(
                "Handshake fallido. Status: %s, Body: %s",
                response.status_code, response.text)
            return response.status_code

        json = response.json()

        self.credentials = TypeAdapter(RobotCredentials).validate_python(json)
        self._credentials_obtained_at = time.monotonic()


        self.logger.info("Conexion exitosa con el servidor.")
        return 200

    async def connect_with_retry(self, base_delay: int = 5, max_delay: int = 300) -> bool:
        """Registra el robot y reintenta handshake hasta ser aprobado.

        El backoff es `asyncio.sleep` (cancelable al instante); sólo las llamadas
        HTTP bloqueantes van a un thread. Un `time.sleep` dentro del executor
        dejaba threads dormidos (hasta `max_delay`) que retenían el cierre de
        `asyncio.run` → `docker stop` terminaba en SIGKILL.

        El registro se hace una vez por proceso; si falla (red caída, 5xx) se
        reintenta en cada vuelta en lugar de quedar haciendo handshakes contra un
        robot que la API no conoce.
        """
        attempt = 0
        while True:
            if not self._registered:
                self._registered = await asyncio.to_thread(self.register)

            status_code = await asyncio.to_thread(self.connect)

            if status_code == 200:
                return True

            delay = min(base_delay * (2 ** attempt), max_delay)
            if status_code == 403:
                self.logger.info(
                    "Robot pendiente de aprobacion. Reintentando en %ds...",
                    delay)
            else:
                self.logger.warning(
                    "Error inesperado (status %s). Reintentando en %ds...",
                    status_code, delay)
            await asyncio.sleep(delay)
            attempt += 1

    def _create_strong_random_psw(self, longitud=24) -> str:
        caracteres = string.ascii_letters + string.digits + string.punctuation
        return ''.join(secrets.choice(caracteres) for i in range(longitud))
