from typing import Optional
from pydantic import BaseModel

from .schemas import SelectionType

class ChatContext(BaseModel):
    selection_type: Optional[SelectionType] = None
    value: Optional[str] = None
    summary: Optional[str] = None
    active_flow: Optional[str] = None

    value_aliases: dict[str, str] = {}
