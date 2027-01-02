class DomainException(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(self.message)


class EntityNotFoundError(DomainException):
    pass


class AuthenticationError(DomainException):
    pass


class BusinessLogicError(DomainException):
    pass


class UnclearEntryError(BusinessLogicError):
    def __init__(self, message: str, entries: list):
        super().__init__(message)
        self.entries = entries


class BookResolutionError(EntityNotFoundError):
    pass


class UsageLimitError(DomainException):
    pass


class DemoLimitError(UsageLimitError):
    pass


class ExternalServiceError(DomainException):
    def __init__(self, service: str, message: str):
        super().__init__(f"{service}: {message}")
