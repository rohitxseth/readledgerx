class DomainException(Exception):
    """Base class for domain exceptions."""
    def __init__(self, message: str):
        self.message = message
        super().__init__(self.message)

class EntityNotFoundError(DomainException):
    """Raised when an entity is not found in the database/repository."""
    pass

class AuthenticationError(DomainException):
    """Raised during authentication failures (invalid credentials, expired token, etc)."""
    pass

class BusinessLogicError(DomainException):
    """Raised when a business rule is violated."""
    pass
