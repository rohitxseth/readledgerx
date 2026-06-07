import logging
from app.events.user_events import UserRegisteredEvent, UserLoggedInEvent

logger = logging.getLogger(__name__)


def on_user_registered(event: UserRegisteredEvent) -> None:
    logger.info("New user registered: %s (id=%s)", event.email, event.user_id)
    # TODO: send welcome email


def on_user_logged_in(event: UserLoggedInEvent) -> None:
    logger.info("User logged in: %s (id=%s)", event.email, event.user_id)
    # TODO: update analytics
