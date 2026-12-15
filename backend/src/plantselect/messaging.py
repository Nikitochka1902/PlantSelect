from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID, uuid4


@dataclass(frozen=True)
class Command:
    command_id: UUID = field(default_factory=uuid4, kw_only=True)
    correlation_id: UUID = field(default_factory=uuid4, kw_only=True)


@dataclass(frozen=True)
class Event:
    event_type: str
    aggregate_id: UUID
    aggregate_version: int
    payload: dict[str, Any]
    correlation_id: UUID
    causation_id: UUID
    event_version: int = 1
    id: UUID = field(default_factory=uuid4)


class MessageBus:
    def __init__(self, unit_of_work, dispatcher):
        self.unit_of_work = unit_of_work
        self.dispatcher = dispatcher
        self.handlers: dict[type[Command], Callable] = {}

    def register(self, command_type, handler):
        if command_type in self.handlers:
            raise ValueError(f"Handler already registered for {command_type.__name__}")
        self.handlers[command_type] = handler

    def execute(self, command):
        handler = self.handlers[type(command)]
        with self.unit_of_work() as uow:
            result = handler(command, uow)
            event_ids = uow.commit()
        self.dispatcher.deliver_after_commit(event_ids)
        return result
