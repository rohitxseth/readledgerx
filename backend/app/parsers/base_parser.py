from abc import ABC, abstractmethod
from app.domain import Intent


class IntentParser(ABC):
    @abstractmethod
    async def parse(self, message: str) -> Intent:
        pass
