from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LogEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    time: datetime
    level: str
    logger: str
    message: str
