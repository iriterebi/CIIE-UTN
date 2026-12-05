from uuid import UUID

from pydantic import BaseModel


class UserWsAuthentication(BaseModel):
    token: str
    robot_id: UUID
