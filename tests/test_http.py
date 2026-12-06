import asyncio

import httpx
import pytest

from common.http import ServiceError, call, create_app, json_body, validated_body
from common.models import Artifact


@pytest.mark.parametrize("error,status", [(httpx.ConnectError("offline"), 503), (httpx.ReadTimeout("slow"), 504)])
def test_network_errors(error, status):
    def handler(request):
        raise error

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ServiceError) as caught:
                await call(client, "analysis", "GET", "http://analysis/health")
            assert caught.value.status == status
            assert caught.value.detail["service"] == "analysis"

    asyncio.run(scenario())


@pytest.mark.parametrize("upstream,expected", [(500, 502), (404, 404), (413, 413)])
def test_upstream_errors(upstream, expected):
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(upstream))) as client:
            with pytest.raises(ServiceError) as caught:
                await call(client, "store", "POST", "http://store/artifacts")
            assert caught.value.status == expected

    asyncio.run(scenario())


def test_invalid_json():
    with pytest.raises(ServiceError) as caught:
        json_body(httpx.Response(200, text="broken"), "store")
    assert caught.value.status == 502


def test_invalid_upstream_contract():
    with pytest.raises(ServiceError) as caught:
        validated_body(httpx.Response(200, json={"id": "invalid"}), "store", Artifact)
    assert caught.value.status == 502


def test_error_json():
    app = create_app("Test")

    @app.get("/failure")
    def failure():
        raise ServiceError("store", "Недоступен", 503, submission_id="123")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/failure")
            assert response.status_code == 503
            assert response.json()["error"]["submission_id"] == "123"

    asyncio.run(scenario())
