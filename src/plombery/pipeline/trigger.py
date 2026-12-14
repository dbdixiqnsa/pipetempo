from datetime import datetime
from typing import Optional

from apscheduler.triggers.base import BaseTrigger
from pydantic import BaseModel


class Trigger(BaseModel):
    id: str
    name: str
    schedule: BaseTrigger
    description: Optional[str] = __doc__
    params: Optional[BaseModel] = None
    paused: bool = False
    next_fire_time: Optional[datetime] = None
    is_ui_schedule: bool = False

    class Config:
        arbitrary_types_allowed = True

        json_encoders = {
            BaseTrigger: lambda v: str(v),
        }
