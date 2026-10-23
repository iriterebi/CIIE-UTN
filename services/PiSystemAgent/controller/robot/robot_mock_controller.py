import logging
import queue
import random

from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, RobotCapabilities, RobotCommand,
    ToggleCommandDescriptor, TypedCommandDescriptor,
)
from contract.robot import RobotStatus
from contract.telemetry import ArmTelemetry

from .responses import CommandsDescriptionRobotResponse, InvalidCommandError, RobotResponse, StrRobotResponse

MOCK_CAPABILITIES = KnownCapabilities(
    kind="arm",
    commands=[
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
        LiteralCommandDescriptor(command="restart"),
        TypedCommandDescriptor(command="motor_speed", type="ufloat"),
    ],
)


class RobotMockController:
    """Robot simulado (brazo de 7 servos). Replica el contrato real, validación de
    comandos incluida, para que el modo demo ejercite las capabilities."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.logger.warning("RobotMockController is active. No physical robot commands will be sent.")
        self._responses: queue.Queue[RobotResponse | None] = queue.Queue()

    def connect(self):
        # Resetear la cola sobrevive un segundo connect() tras disconnect() (Finding 1).
        self._responses = queue.Queue()
        # Anunciar al conectar imita al driver real, que publica sus capabilities al arrancar.
        self._responses.put(CommandsDescriptionRobotResponse(MOCK_CAPABILITIES))
        self.logger.info("Mock robot connected (no-op).")

    def disconnect(self):
        self.stop_reading()
        self.logger.info("Mock robot disconnected (no-op).")

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.disconnect()

    def request_capabilities(self, timeout: float = 2.0) -> RobotCapabilities:
        return MOCK_CAPABILITIES

    def send_command(self, cmd: RobotCommand):
        if not MOCK_CAPABILITIES.accepts(cmd):
            self.logger.warning("Comando inválido: %s", cmd)
            raise InvalidCommandError(f"comando desconocido: {cmd.name}")
        self.logger.info("Mock robot received command: %s", cmd)
        self._responses.put(StrRobotResponse("OK"))

    def read_response(self) -> RobotResponse | None:
        return self._responses.get()

    def stop_reading(self) -> None:
        self._responses.put(None)

    def execute_sequence(self, commands: list[str]):
        self.logger.info("Mock robot executing command sequence (simulated):")
        for command in commands:
            if command:
                self.send_command(RobotCommand(name=command))

    def get_status(self) -> RobotStatus:
        def servo() -> int:
            return random.randint(0, 180)

        return RobotStatus(
            status="online",
            mock=True,
            node=None,
            telemetry=ArmTelemetry(
                base=servo(), cuerpo=servo(), hombro=servo(), brazo=servo(),
                antebrazo_1=servo(), antebrazo_2=servo(), mano=servo(),
            ),
        )
