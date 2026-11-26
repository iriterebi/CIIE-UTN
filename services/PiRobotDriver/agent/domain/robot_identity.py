"""Identidad del robot: el firmware anuncia `robot=<código>` al arrancar y responde la
consulta `robot`. Si el driver no recibió el anuncio, consulta a los 3 s de abrir el
puerto (el Uno se reinicia al abrirlo) y después cada 5 s, hasta recibir un código.

Puro: no importa rclpy ni serial, para poder testearlo en el host.
"""

ROBOT_PREFIX = "robot="
QUERY_LINE = "robot"


def parse_robot_line(line: str) -> str | None:
    """El código de una línea `robot=<código>`, o None si la línea no es eso.

    No valida el código: uno vacío o con caracteres inválidos simplemente no está en el
    catálogo, que valida sus claves.
    """
    if not line.startswith(ROBOT_PREFIX):
        return None
    return line[len(ROBOT_PREFIX):]


class RobotCodeQuery:
    """Cuándo consultar el código al firmware."""

    FIRST_DELAY_S: float = 3.0
    RETRY_S: float = 5.0

    def __init__(self, opened_at: float) -> None:
        self._next_at: float | None = opened_at + self.FIRST_DELAY_S

    def due(self, now: float) -> bool:
        """True si hay que enviar la consulta ahora; la siguiente queda en now + RETRY_S."""
        if self._next_at is None or now < self._next_at:
            return False
        self._next_at = now + self.RETRY_S
        return True

    def resolve(self) -> None:
        """Llegó un `robot=` (conocido o no): no se consulta más."""
        self._next_at = None
