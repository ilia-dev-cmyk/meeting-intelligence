"""WebSocket endpoint tested by direct invocation with a fake ASGI websocket."""

from app.api.v1.endpoints.ws import meeting_events_ws
from app.repositories.user import UserRepository
from app.utils.enums import MeetingStatus
from tests.conftest import auth_headers, seed_file_and_meeting


class FakeWebSocket:
    def __init__(self):
        self.accepted = False
        self.sent: list[dict] = []
        self.closed_with: tuple[int, str] | None = None

    async def accept(self):
        self.accepted = True

    async def send_json(self, payload):
        self.sent.append(payload)

    async def close(self, code=1000, reason=""):
        self.closed_with = (code, reason)


async def test_ws_happy_path(client, db, broadcaster):
    headers, tokens = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)

    await broadcaster.publish(meeting.id, MeetingStatus.transcribing)
    await broadcaster.publish(meeting.id, MeetingStatus.summarizing)
    await broadcaster.publish(meeting.id, MeetingStatus.finished)

    ws = FakeWebSocket()
    await meeting_events_ws(
        ws,
        meeting_id=meeting.id,
        token=tokens["access_token"],
        db=db,
        broadcaster=broadcaster,
        settings=_settings(),
    )
    assert ws.accepted
    stages = [m["stage"] for m in ws.sent]
    assert "transcribing" in stages
    assert stages.count("finished") >= 1
    assert all(m["meeting_id"] == str(meeting.id) for m in ws.sent)
    assert ws.closed_with is None


async def test_ws_rejects_bad_token(client, db, broadcaster):
    ws = FakeWebSocket()
    await meeting_events_ws(
        ws,
        meeting_id="00000000-0000-0000-0000-000000000000",
        token="bad-token",
        db=db,
        broadcaster=broadcaster,
        settings=_settings(),
    )
    assert ws.closed_with is not None
    assert ws.closed_with[0] == 4401


async def test_ws_rejects_foreign_meeting(client, db, broadcaster):
    headers, tokens = await auth_headers(client, email="owner2@example.com")
    other_headers, other_tokens = await auth_headers(client, email="stranger@example.com")
    owner = await UserRepository(db).get_by_email("owner2@example.com")
    _, meeting = await seed_file_and_meeting(db, owner)

    ws = FakeWebSocket()
    await meeting_events_ws(
        ws,
        meeting_id=meeting.id,
        token=other_tokens["access_token"],
        db=db,
        broadcaster=broadcaster,
        settings=_settings(),
    )
    assert ws.closed_with == (4403, "Meeting not found or access denied")


def _settings():
    from app.config import get_settings

    return get_settings()
