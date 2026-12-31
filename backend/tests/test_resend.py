from datetime import timedelta

import httpx
import pytest

from app.config.settings import settings
from app.core.exceptions import ExternalServiceError
from app.integrations.resend import ResendClient
from app.services.auth_service import CODE_LIFETIME

EMAIL = "reader@example.com"


@pytest.fixture
def resend(monkeypatch):
    requests, status = [], [200]

    def respond(request):
        requests.append(request)
        return httpx.Response(status[0], json={"message": "domain is not verified"})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    monkeypatch.setattr(settings, "resend_api_key", "re_secret")
    return requests, status


async def test_the_email_carries_the_code_and_how_long_it_works(resend):
    requests, _ = resend
    await ResendClient().send_login_code(EMAIL, "048213")

    (request,) = requests
    message = httpx.Response(200, content=request.content).json()
    assert request.headers["authorization"] == "Bearer re_secret"
    assert message["from"] == "ReadLedger <login@readledger.in>"
    assert message["to"] == EMAIL
    assert message["subject"] == "048213 is your ReadLedger code"
    assert "048213" in message["html"]
    assert f"{CODE_LIFETIME // timedelta(minutes=1)} minutes" in message["html"]


async def test_a_refused_email_is_explained_without_leaking_the_key(resend, caplog):
    _, status = resend
    status[0] = 403
    with pytest.raises(ExternalServiceError, match="try again in a minute"):
        await ResendClient().send_login_code(EMAIL, "048213")
    assert "domain is not verified" in caplog.text
    assert "re_secret" not in caplog.text


async def test_without_a_key_the_code_goes_to_the_log(resend, monkeypatch, caplog):
    requests, _ = resend
    monkeypatch.setattr(settings, "resend_api_key", None)
    await ResendClient().send_login_code(EMAIL, "048213")
    assert "048213" in caplog.text and requests == []
