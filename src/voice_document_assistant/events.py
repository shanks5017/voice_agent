from typing import Any, Dict

from pydantic import BaseModel, Field


class BaseEvent(BaseModel):
    type_t: str = Field(serialization_alias="type")


class StartEvent(BaseEvent):
    instructions: str


class StopEvent(BaseEvent):
    message: str


class AudioSentEvent(BaseEvent):
    data: bytes


class AudioReceivedEvent(BaseEvent):
    data: bytes


class TextSentEvent(BaseEvent):
    text: str


class TextReceivedEvent(BaseEvent):
    text: str


class ToolCallEvent(BaseEvent):
    tool_name: str
    tool_args: Dict[str, Any]


class ToolCallResultEvent(BaseEvent):
    tool_name: str
    tool_result: Any
