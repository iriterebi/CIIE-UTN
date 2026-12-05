import asyncio
import time

from controller.server.server_service import ServerServices


def _make_service(monkeypatch, status_code: int) -> ServerServices:
    service = ServerServices(
        base_url="http://api.example/m2m/robot/",
        metadata_file="/tmp/unused-robot-metadata.json",
    )
    monkeypatch.setattr(service, "register", lambda: False)
    monkeypatch.setattr(service, "connect", lambda: status_code)
    return service


def test_cancelar_durante_el_backoff_no_retiene_el_apagado(monkeypatch):
    """Regresión: el backoff de connect_with_retry no debe dejar un thread
    dormido que bloquee el cierre de asyncio.run (docker stop → SIGKILL)."""
    service = _make_service(monkeypatch, status_code=403)

    async def main():
        task = asyncio.create_task(service.connect_with_retry(base_delay=5))
        await asyncio.sleep(0.1)  # ya entró al backoff de 5s
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    t0 = time.monotonic()
    asyncio.run(main())
    assert time.monotonic() - t0 < 1.0


def test_reintenta_hasta_el_handshake_exitoso(monkeypatch):
    service = _make_service(monkeypatch, status_code=0)
    statuses = iter([0, 403, 200])
    monkeypatch.setattr(service, "connect", lambda: next(statuses))

    assert asyncio.run(service.connect_with_retry(base_delay=0)) is True


# --- authenticate(): fuente única de credenciales (bug §1.4, registro doble) ---

import json
import threading

from controller.server.server_service import AccessToken, RobotCredentials


def _creds(expires_in: int = 3600) -> RobotCredentials:
    return RobotCredentials(access_token=AccessToken(
        access_token="jwt", token_type="bearer", scope="robot", expires_in=expires_in))


def _make_counting_service(tmp_path, *, expires_in: int = 3600, create: bool = False):
    """Servicio con register/connect falsos que cuentan llamadas (y tardan un poco,
    para que dos llamadores concurrentes se solapen si no hay lock)."""
    metadata = tmp_path / "robot-metadata.json"
    if not create:
        metadata.write_text(json.dumps({"robot_id": "ext-1", "robot_psw": "psw"}))
    service = ServerServices(
        base_url="http://api.example/m2m/robot/",
        metadata_file=str(metadata),
        create_default_config=create,
    )
    calls = {"register": 0, "connect": 0}
    lock = threading.Lock()

    def register():
        with lock:
            calls["register"] += 1
        time.sleep(0.05)
        return True

    def connect():
        with lock:
            calls["connect"] += 1
        time.sleep(0.05)
        service.credentials = _creds(expires_in)
        service._credentials_obtained_at = time.monotonic()
        return 200

    service.register = register  # type: ignore[method-assign]
    service.connect = connect  # type: ignore[method-assign]
    return service, calls, metadata


def test_authenticate_concurrente_registra_y_hace_handshake_una_sola_vez(tmp_path):
    service, calls, _ = _make_counting_service(tmp_path)

    async def main():
        return await asyncio.gather(service.authenticate(), service.authenticate())

    first, second = asyncio.run(main())

    assert calls == {"register": 1, "connect": 1}
    assert first is second


def test_authenticate_concurrente_sin_metadata_genera_una_sola_identidad(tmp_path):
    service, _, metadata = _make_counting_service(tmp_path, create=True)
    generated: list[str] = []
    original = service.create_default_config

    def counting_create():
        original()
        generated.append(json.loads(metadata.read_text())["robot_id"])

    service.create_default_config = counting_create  # type: ignore[method-assign]

    async def main():
        await asyncio.gather(service.authenticate(), service.authenticate())

    asyncio.run(main())

    assert len(generated) == 1
    assert service.identity.external_identifier == generated[0]


def test_authenticate_reutiliza_token_vigente(tmp_path):
    service, calls, _ = _make_counting_service(tmp_path, expires_in=3600)

    async def main():
        await service.authenticate()
        await service.authenticate()  # p. ej. reconexión WS tras corte de red

    asyncio.run(main())

    assert calls == {"register": 1, "connect": 1}


def test_authenticate_token_vencido_hace_handshake_nuevo_sin_re_registrar(tmp_path):
    # expires_in menor que el margen → nunca se considera vigente.
    service, calls, _ = _make_counting_service(tmp_path, expires_in=10)

    async def main():
        await service.authenticate()
        await service.authenticate()

    asyncio.run(main())

    assert calls == {"register": 1, "connect": 2}


def test_registro_fallido_se_reintenta_en_el_loop(monkeypatch):
    service = _make_service(monkeypatch, status_code=0)
    registers = iter([False, True])
    calls = {"register": 0}

    def register():
        calls["register"] += 1
        return next(registers)

    statuses = iter([0, 200])
    monkeypatch.setattr(service, "register", register)
    monkeypatch.setattr(service, "connect", lambda: next(statuses))

    assert asyncio.run(service.connect_with_retry(base_delay=0)) is True
    assert calls["register"] == 2
