from dataclasses import dataclass
from datetime import datetime
import uuid as uuid_module


@dataclass
class User:
    id: uuid_module.UUID
    email: str
    username: str | None
    created_at: datetime
    hashed_password: str | None = None

    @classmethod
    def from_db(cls, row: dict) -> "User":
        return cls(
            id=row["id"],
            email=row["email"],
            username=row.get("username"),
            created_at=row["created_at"],
            hashed_password=row.get("hashed_password") or row.get("password_hash"),
        )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "email": self.email,
            "username": self.username,
            "created_at": self.created_at,
        }
