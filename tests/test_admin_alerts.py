import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://user:pass@localhost/order_db")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")

import pytest  # noqa: E402

from app.integrations import outbound  # noqa: E402
from app.models.order_enums import JobStatusEnum  # noqa: E402
from app.services import operations  # noqa: E402

JOB = SimpleNamespace(
    job_id="j1",
    job_number="FCS-1",
    customer_id="cust",
    customer_name="Sara",
    agent_id="drv",
    admin_note=None,
    updated_at=None,
    status=JobStatusEnum.ASSIGNED,
)


class FakeDb:
    def add(self, row):
        row.created_at = None

    def commit(self):
        pass

    def refresh(self, row):
        pass


@pytest.fixture
def sent(monkeypatch):
    log = {"admins": [], "users": []}
    monkeypatch.setattr(operations, "notify_admins", lambda **kw: log["admins"].append(kw))
    monkeypatch.setattr(operations, "send_notification_event", lambda **kw: log["users"].append(kw["user_id"]))
    monkeypatch.setattr(operations, "assert_job_view", lambda db, job_id, ctx: JOB)
    return log


def _ctx(user_id, role):
    return SimpleNamespace(user_id=user_id, role_type=role)


def _chat(ctx, message_type="text"):
    operations.chat_send_api(
        FakeDb(), ctx, job_id="j1", sender_id=ctx.user_id, message_type=message_type, body="Hello", payload=None
    )


def test_customer_message_reaches_admins_and_driver(sent):
    _chat(_ctx("cust", "customer"))
    assert sent["users"] == ["drv"]
    assert len(sent["admins"]) == 1
    assert "Sara" in sent["admins"][0]["title"]


def test_admin_message_is_not_echoed_to_admins(sent):
    _chat(_ctx("adm", "admin"))
    assert sent["admins"] == []
    assert sorted(sent["users"]) == ["cust", "drv"]


def test_system_message_does_not_alert_admins_twice(sent):
    _chat(_ctx("drv", "agent"), message_type="system")
    assert sent["admins"] == []


def test_cancelling_tells_everyone_else(sent):
    operations.cancel_job_api(FakeDb(), _ctx("cust", "customer"), job_id="j1", reason="x")
    assert sent["users"] == ["drv"]
    assert len(sent["admins"]) == 1


def test_admin_lookup_and_exclusion(monkeypatch):
    roles, users = [], []
    monkeypatch.setattr(outbound, "_fetch_user_ids_by_role", lambda r: roles.append(r) or ["a1", "a2"])
    monkeypatch.setattr(outbound, "send_notification_event", lambda **kw: users.append(kw["user_id"]))
    outbound._notify_admins_now("t", "b", {}, "a2")
    assert roles == [["admin", "hub_manager"]]
    assert users == ["a1"]
