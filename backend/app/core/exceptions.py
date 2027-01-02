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
    def __init__(self, entries: list, all_fit: bool):
        found = "More than one entry fits" if all_fit else "No entry fits that"
        ask = "Which one do you mean?" if len(entries) > 1 else "Is that the one?"
        listed = "; ".join(map(str, entries))
        super().__init__(f"{found}. The closest: {listed}. {ask}")
        self.entries = entries
        self.all_fit = all_fit


class BookResolutionError(EntityNotFoundError):
    pass


class UsageLimitError(DomainException):
    pass


class DemoLimitError(UsageLimitError):
    pass


class ExternalServiceError(DomainException):
    def __init__(self, service: str, message: str):
        super().__init__(f"{service}: {message}")
