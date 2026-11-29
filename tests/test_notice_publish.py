"""持久化发布通知（公告）测试：创建/列表/详情/撤销接口与到期发布服务。

运行：PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_notice_publish.py'
"""

import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import httpx

with redirect_stdout(io.StringIO()):
    import test_auth_tokens as token_tests
    import test_user_crud as user_tests
    from console_server.api.v1.endpoints import notifications
    from console_server.model.auth_session import AuthSession
    from console_server.model.common import Base
    from console_server.model.notice import NOTICE_STATUS_PENDING, NOTICE_STATUS_PUBLISHED, Notice
    from console_server.model.rbac import Permission, Role, User
    from console_server.services import notice as notice_service
    from console_server.utils.auth import get_password_hash, issue_session_tokens

NOW = datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


class NoticeEndpointTests(unittest.IsolatedAsyncioTestCase):
    """通知 REST 接口：权限边界、列表可见性与撤销规则。"""

    def setUp(self):
        self.fixture = token_tests.TokenIdentityTests()
        self.fixture.password_hash = "unused-for-notices"
        self.fixture.setUp()
        self.fixture.app.include_router(notifications.router, prefix="/api/v1")
        # user 1（original）授予全局管理员；user 2（other）保持普通用户
        from sqlalchemy.orm import Session

        with Session(self.fixture.engine) as db:
            admin = db.get(User, 1)
            admin.roles = [Role(name="admin", display_name="管理员", is_active=True,
                                permissions=[Permission(name="api:*", display_name="全局管理")])]
            db.commit()
        self.admin_token = self._token_for(1)
        self.plain_token = self._token_for(2)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.fixture.app), base_url="http://test"
        )

    def _token_for(self, user_id: int) -> str:
        from sqlalchemy.orm import Session

        with Session(self.fixture.engine) as db:
            session = AuthSession(
                id=uuid4(),
                user_uuid=db.get(User, user_id).uuid,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
            tokens = issue_session_tokens(db.get(User, user_id), session)
            db.add(session)
            db.commit()
            return tokens["access_token"]

    async def asyncTearDown(self):
        await self.client.aclose()
        self.fixture.tearDown()

    async def _create(self, *, token: str, publish_at: datetime | None = None, **overrides):
        body = {
            "title": "系统升级通知",
            "content": "今晚 22:00 系统升级维护",
            "level": "info",
            "publish_at": _iso(publish_at or NOW + timedelta(hours=1)),
        }
        body.update(overrides)
        return await self.client.post(
            "/api/v1/notifications", json=body,
            headers={"Authorization": f"Bearer {token}"},
        )

    async def _seed(self, *, status: str, publish_at: datetime, title: str = "历史通知"):
        from sqlalchemy.orm import Session

        notice = Notice(
            id=uuid4(), title=title, content="正文", level="info",
            publish_at=publish_at, status=status,
        )
        with Session(self.fixture.engine) as db:
            db.add(notice)
            db.commit()
            return str(notice.id)

    async def test_admin_creates_pending_notice(self):
        response = await self._create(token=self.admin_token)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "pending")
        self.assertEqual(data["title"], "系统升级通知")
        self.assertEqual(data["level"], "info")
        self.assertEqual(data["creator_name"], "original")
        self.assertFalse(data["published_at"])

    async def test_plain_user_cannot_create(self):
        response = await self._create(token=self.plain_token)
        self.assertEqual(response.status_code, 403)

    async def test_create_rejects_past_publish_at(self):
        response = await self._create(
            token=self.admin_token, publish_at=NOW - timedelta(minutes=1)
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("发布时间", response.json()["detail"])

    async def test_list_hides_pending_from_plain_user(self):
        pending_id = await self._seed(status=NOTICE_STATUS_PENDING, publish_at=NOW + timedelta(hours=1))
        published_id = await self._seed(
            status=NOTICE_STATUS_PUBLISHED, publish_at=NOW - timedelta(hours=1), title="已发布公告"
        )

        plain = await self.client.get(
            "/api/v1/notifications", headers={"Authorization": f"Bearer {self.plain_token}"}
        )
        self.assertEqual(plain.status_code, 200)
        plain_ids = {item["id"] for item in plain.json()["items"]}
        self.assertEqual(plain_ids, {published_id})

        admin = await self.client.get(
            "/api/v1/notifications", headers={"Authorization": f"Bearer {self.admin_token}"}
        )
        self.assertEqual(admin.status_code, 200)
        admin_ids = {item["id"] for item in admin.json()["items"]}
        self.assertEqual(admin_ids, {pending_id, published_id})

    async def test_detail_visibility_follows_status(self):
        pending_id = await self._seed(status=NOTICE_STATUS_PENDING, publish_at=NOW + timedelta(hours=1))
        published_id = await self._seed(
            status=NOTICE_STATUS_PUBLISHED, publish_at=NOW - timedelta(hours=1)
        )

        plain_pending = await self.client.get(
            f"/api/v1/notifications/{pending_id}",
            headers={"Authorization": f"Bearer {self.plain_token}"},
        )
        self.assertEqual(plain_pending.status_code, 404)

        plain_published = await self.client.get(
            f"/api/v1/notifications/{published_id}",
            headers={"Authorization": f"Bearer {self.plain_token}"},
        )
        self.assertEqual(plain_published.status_code, 200)
        self.assertEqual(plain_published.json()["content"], "正文")

        admin_pending = await self.client.get(
            f"/api/v1/notifications/{pending_id}",
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(admin_pending.status_code, 200)

    async def test_cancel_only_pending_notice_by_admin(self):
        pending_id = await self._seed(status=NOTICE_STATUS_PENDING, publish_at=NOW + timedelta(hours=1))
        published_id = await self._seed(
            status=NOTICE_STATUS_PUBLISHED, publish_at=NOW - timedelta(hours=1)
        )

        by_plain = await self.client.delete(
            f"/api/v1/notifications/{pending_id}",
            headers={"Authorization": f"Bearer {self.plain_token}"},
        )
        self.assertEqual(by_plain.status_code, 403)

        published_cancel = await self.client.delete(
            f"/api/v1/notifications/{published_id}",
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(published_cancel.status_code, 400)

        pending_cancel = await self.client.delete(
            f"/api/v1/notifications/{pending_id}",
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(pending_cancel.status_code, 200)

        gone = await self.client.get(
            f"/api/v1/notifications/{pending_id}",
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(gone.status_code, 404)


class PublishDueNoticesTests(unittest.IsolatedAsyncioTestCase):
    """到期发布服务：广播、状态流转与幂等。"""

    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        with Session(self.engine, expire_on_commit=False) as db:
            self.due = Notice(
                id=uuid4(), title="到期通知", content="长" * 600, level="warning",
                publish_at=NOW - timedelta(minutes=5),
            )
            self.future = Notice(
                id=uuid4(), title="未来通知", content="正文",
                publish_at=NOW + timedelta(hours=1),
            )
            db.add_all([self.due, self.future])
            db.commit()
            self.due_id, self.future_id = self.due.id, self.future.id

    async def asyncTearDown(self):
        self.engine.dispose()

    def _session(self):
        from sqlalchemy.orm import Session

        return user_tests.AsyncSessionAdapter(Session(self.engine, expire_on_commit=False))

    async def test_publishes_only_due_notices_and_broadcasts(self):
        broadcasted = []

        async def fake_broadcast(event, data):
            broadcasted.append((event, data))

        with patch.object(notice_service, "broadcast", fake_broadcast):
            published = await notice_service.publish_due_notices(self._session(), now=NOW)

        self.assertEqual([notice.id for notice in published], [self.due_id])
        self.assertEqual(len(broadcasted), 1)
        event, data = broadcasted[0]
        self.assertEqual(event, "notice")
        self.assertEqual(data["id"], str(self.due_id))
        self.assertEqual(data["title"], "到期通知")
        self.assertEqual(data["level"], "warning")
        # 超长正文按推送载荷上限截断
        self.assertEqual(len(data["content"]), notice_service.MAX_PUSH_CONTENT_LENGTH)

        from sqlalchemy.orm import Session

        with Session(self.engine) as db:
            due, future = db.get(Notice, self.due_id), db.get(Notice, self.future_id)
            self.assertEqual(due.status, NOTICE_STATUS_PUBLISHED)
            # SQLite 读回 naive datetime，按时间戳比较
            self.assertEqual(due.published_at.replace(tzinfo=None), NOW.replace(tzinfo=None))
            self.assertEqual(future.status, NOTICE_STATUS_PENDING)

    async def test_rerun_does_not_rebroadcast(self):
        broadcasted = []

        async def fake_broadcast(event, data):
            broadcasted.append((event, data))

        with patch.object(notice_service, "broadcast", fake_broadcast):
            await notice_service.publish_due_notices(self._session(), now=NOW)
            await notice_service.publish_due_notices(self._session(), now=NOW)

        self.assertEqual(len(broadcasted), 1)

    async def test_no_due_notices_returns_empty(self):
        published = await notice_service.publish_due_notices(self._session(), now=NOW - timedelta(hours=2))
        self.assertEqual(published, [])


if __name__ == "__main__":
    unittest.main()
