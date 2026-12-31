import logging

import httpx

from app.config.settings import settings
from app.core.exceptions import ExternalServiceError

logger = logging.getLogger(__name__)

_LOGIN_CODE = """
<div style="font-family: sans-serif; font-size: 16px">
  <p>Your code to log in to ReadLedger:</p>
  <p style="font-size: 32px; font-weight: bold; letter-spacing: 6px">{code}</p>
  <p>It works for 10 minutes. If you didn't ask for it, you can ignore this email.</p>
</div>
"""


class ResendClient:
    URL = "https://api.resend.com/emails"

    async def send_login_code(self, email: str, code: str) -> None:
        if not settings.resend_api_key:
            logger.warning("No RESEND_API_KEY: the code for %s is %s", email, code)
            return

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    self.URL,
                    headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                    json={
                        "from": settings.email_from,
                        "to": email,
                        "subject": f"{code} is your ReadLedger code",
                        "html": _LOGIN_CODE.format(code=code),
                    },
                )
                response.raise_for_status()
        except httpx.HTTPError as e:
            refused = isinstance(e, httpx.HTTPStatusError)
            logger.error("Login code not sent: %s", e.response.text if refused else e)
            raise ExternalServiceError(
                "Email", "your code couldn't be sent. Please try again in a minute."
            ) from e
