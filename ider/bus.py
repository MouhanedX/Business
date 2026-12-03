"""Bus de messages en mémoire inspiré des topics MQTT."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from typing import Callable


@dataclass(frozen=True, slots=True)
class BusMessage:
    """Message transporté par le bus simulé."""

    topic: str
    payload: object
    ts: datetime


class MessageBus:
    """Bus local avec files par topic et abonnements exacts."""

    def __init__(self) -> None:
        self._queues: dict[str, deque[BusMessage]] = defaultdict(deque)
        self._subscribers: dict[str, list[Callable[[BusMessage], None]]] = defaultdict(list)

    def publish(self, message: BusMessage) -> None:
        """Ajoute un message à sa file et notifie les abonnés."""
        self._queues[message.topic].append(message)
        for callback in self._subscribers[message.topic]:
            callback(message)

    def subscribe(self, topic: str, callback: Callable[[BusMessage], None]) -> None:
        """Abonne un callback à un topic MQTT exact."""
        self._subscribers[topic].append(callback)

    def receive(self, topic: str) -> BusMessage | None:
        """Retire le prochain message du topic, ou renvoie ``None``."""
        queue = self._queues[topic]
        return queue.popleft() if queue else None
