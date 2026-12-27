import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.api.cowork import _coach_turn, _practice_enabled
from app.config import settings


@pytest.mark.asyncio
async def test_hosted_coach_owner_and_stream():
    with (patch.object(settings, "sarvam_practice_owner_id", "owner"),
          patch.object(settings, "sarvam_practice_agent_id", "test"),
          patch.object(settings, "sarvam_api_key", "test")):
        assert not _practice_enabled(SimpleNamespace(username="rep", is_active=True, private_coaching=None, id="other"))
        assert _practice_enabled(SimpleNamespace(username="rep", is_active=True, private_coaching=None, id="owner"))
        request = httpx.Request("POST", "https://example.com")
        start = httpx.Response(201, json={"id":"sample"}, request=request)
        events = [{"type":"reasoning-delta","delta":"ignore"}, {"type":"text-delta","delta":"Try"},
                  {"type":"text-delta","delta":" again"}, {"type":"finish"}]
        stream = httpx.Response(200, text="\n".join("data: "+json.dumps(e) for e in events), request=request)
        client = AsyncMock()
        client.get.return_value = httpx.Response(200, json={"scope":"user","isOwnedByMe":True}, request=request)
        client.post.side_effect = [start, stream, start, httpx.Response(200, text="", request=request)]
        with patch("app.api.cowork.get_shared_http_client", return_value=client):
            assert await _coach_turn("discovery", 30) == "Try again"
            prompt = client.post.call_args.kwargs["json"]["message"]["parts"][0]["text"]
            assert set(json.loads(prompt)) == {"skill","goal","difficulty","score"}
            with pytest.raises(ValueError):
                await _coach_turn("discovery", None)
            client.get.return_value = httpx.Response(200, json={"scope":"workspace","isOwnedByMe":True}, request=request)
            with pytest.raises(ValueError, match="Private agent required"):
                await _coach_turn("discovery", 10)
            assert client.post.await_count == 4


@pytest.mark.asyncio
async def test_account_coaching_grants_are_scoped_revocable_and_metered():
    from uuid import uuid4
    from app.main import app
    from tests.auth_helpers import login_as_admin, login_as_limited
    username = "trainee" + uuid4().hex[:10]
    data = dict(username=username, email=username+"@example.invalid", display_name="Test",
                password=uuid4().hex, daily_turn_limit=1, private_coaching=True)
    url = "/api/cowork/practice/coach"
    transport = httpx.ASGITransport(app=app)
    async with (httpx.AsyncClient(transport=transport,base_url="http://test") as admin,
                httpx.AsyncClient(transport=transport,base_url="http://test") as rep,
                httpx.AsyncClient(transport=transport,base_url="http://test") as guest):
        await login_as_admin(admin)
        await login_as_limited(guest)
        with (patch.object(settings,"sarvam_practice_agent_id","agent"),
              patch.object(settings,"sarvam_api_key","test"),
              patch("app.api.cowork._coach_turn",new=AsyncMock(return_value="Example")) as turn):
            created = (await admin.post("/api/admin/users",json=data)).json()["user"]
            path = "/api/admin/users/"+created["id"]
            assert created["permissions"]["private_coaching"]
            assert (await rep.post("/api/auth/login",json={"identifier":username,"password":data["password"]})).status_code == 200
            assert (await rep.patch(path,json={"private_coaching":True})).status_code == 403
            assert (await guest.post(url)).status_code == 403
            assert (await rep.post(url)).json()["reply"] == "Example"
            assert (await rep.post(url)).status_code == 429
            for flag in (False,True,False):
                updated = await admin.patch(path,json={"private_coaching":flag})
                assert updated.json()["user"]["permissions"]["private_coaching"] is flag
                assert (await rep.get(url)).json()["enabled"] is flag
            assert (await rep.post(url)).status_code == 403
            assert turn.await_count == 1
