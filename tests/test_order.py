"""订单接口测试：归属快照、档位可见性矩阵、count 一致性、跨范围 404。

数据权限机制本体在 tests/test_data_scope.py 已覆盖；这里验证
第一个真实业务资源（Order）在 require_data_permission 接入下的行为。
"""

import unittest
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from console_server.api.v1.endpoints.order import router as order_router
from console_server.core.data_scope import DataScope
from console_server.db.database import get_db
from console_server.model.common import Base
from console_server.model.department import Department
from console_server.model.order import Order
from console_server.model.rbac import Permission, Role, User
from console_server.utils.auth import get_current_user


class DatabaseAdapter:
    """将同步内存会话适配为接口使用的异步方法（同 test_data_scope）。"""

    def __init__(self, session: Session):
        self.session = session

    @property
    def info(self):
        # set_data_scope_ctx 需要在会话 info 上挂数据范围上下文
        return self.session.info

    async def execute(self, statement):
        return self.session.execute(statement)

    def add(self, instance):
        self.session.add(instance)

    async def commit(self):
        self.session.commit()

    async def rollback(self):
        self.session.rollback()

    async def refresh(self, instance):
        self.session.refresh(instance)

    async def flush(self):
        self.session.flush()

    async def delete(self, instance):
        self.session.delete(instance)


ORDER_PERMS = ("api:order:read", "api:order:create", "api:order:update", "api:order:delete")


def make_user(name, *, dept_id=None, scope=DataScope.SELF,
              perms=(), shared_perms=(), custom_depts=()):
    """构造带单角色、订单权限与数据范围的登录用户。

    perms：本用户新建的权限对象；shared_perms：setUp 预建的共享权限
    （permissions.name 唯一，多用户复用同一权限行必须传共享对象）。
    custom_depts：CUSTOM 档授权部门（须传入会话中的真实 Department 对象）。
    """
    role = Role(name=f"{name}_role", display_name=name, is_active=True,
                data_scope=scope,
                permissions=[Permission(name=p, display_name=p) for p in perms]
                + list(shared_perms))
    if scope is DataScope.CUSTOM:
        role.dept_scopes = list(custom_depts)
    return User(uuid=uuid4(), name=name, email=f"{name}@t.io", password="x",
                is_active=True, dept_id=dept_id, roles=[role])


class OrderApiTest(unittest.IsolatedAsyncioTestCase):
    """订单 API：写快照 + 读过滤 + 跨范围 404。"""

    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            # DBAPI 直连（sqlite3）：PRAGMA 需以字符串形式执行
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.database = DatabaseAdapter(self.session)

        # 部门树：1(A) → 3(A子)；2(B) 独立；先提交，供用户/订单外键引用
        self.dept_a = Department(id=1, name="A", path="/1/")
        self.dept_a1 = Department(id=3, name="A1", parent_id=1, path="/1/3/")
        self.dept_b = Department(id=2, name="B", path="/2/")
        self.session.add_all([self.dept_a, self.dept_a1, self.dept_b])
        self.session.commit()

        self.order_perms = [Permission(name=p, display_name=p) for p in ORDER_PERMS]

        self.alice = make_user("alice", dept_id=1, scope=DataScope.DEPT,
                               shared_perms=self.order_perms)
        self.child = make_user("child", dept_id=3, scope=DataScope.DEPT_AND_CHILD,
                               shared_perms=self.order_perms)
        self.bob = make_user("bob", dept_id=2, scope=DataScope.SELF,
                             shared_perms=self.order_perms)
        self.custom = make_user("custom", dept_id=2, scope=DataScope.CUSTOM,
                                shared_perms=self.order_perms,
                                custom_depts=(self.dept_b, self.dept_a1))
        self.admin = make_user("admin", dept_id=1, scope=DataScope.ALL,
                               shared_perms=self.order_perms)
        self.noperm = make_user("noperm", dept_id=1, scope=DataScope.ALL, perms=())
        self.nodept = make_user("nodept", dept_id=None, scope=DataScope.DEPT,
                                shared_perms=self.order_perms)
        self.session.add_all([
            self.alice, self.child, self.bob, self.custom, self.admin,
            self.noperm, self.nodept,
        ])
        self.session.commit()
        # 数据行：alice(1)/admin(1)/bob(2)/child(3)/custom(2)
        self.o1 = Order(id=1, title="订单一", owner_user_uuid=self.alice.uuid, dept_id=1,
                        amount=100)
        self.o2 = Order(id=2, title="订单二", owner_user_uuid=self.admin.uuid, dept_id=1,
                        amount=200, status="processing")
        self.o3 = Order(id=3, title="订单三", owner_user_uuid=self.bob.uuid, dept_id=2,
                        amount=300, status="completed")
        self.o4 = Order(id=4, title="订单四", owner_user_uuid=self.child.uuid, dept_id=3,
                        amount=400)
        self.o5 = Order(id=5, title="订单五", owner_user_uuid=self.custom.uuid, dept_id=2,
                        amount=500, status="cancelled")
        self.session.add_all([self.o1, self.o2, self.o3, self.o4, self.o5])
        self.session.commit()

        self.app = FastAPI()
        self.app.include_router(order_router, prefix="/api/v1")

        async def override_db():
            yield self.database

        self.app.dependency_overrides[get_db] = override_db
        self.current_user = self.alice
        self.app.dependency_overrides[get_current_user] = lambda: self.current_user

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _order_rows(self):
        """直读数据库断言（绕过 ORM 以免触发 fail-closed 过滤）。"""
        return {
            row.id: row
            for row in self.session.execute(
                text("SELECT id, title, amount, status, owner_user_uuid, dept_id FROM orders")
            ).mappings()
        }

    async def request(self, method, path, body=None, query=""):
        from starlette.testclient import TestClient
        with TestClient(self.app) as client:
            response = client.request(
                method, f"/api/v1{path}{query}",
                json=body if body is not None else None)
        return response.status_code, response.json()

    # ---- 创建：归属快照 ----

    async def test_create_snapshots_owner_and_dept(self):
        status_code, data = await self.request("POST", "/order", {
            "title": "新订单", "amount": "88.5", "remark": "备注",
        })
        self.assertEqual(status_code, 200)
        rows = self._order_rows()
        new_id = max(rows)
        self.assertEqual(rows[new_id]["owner_user_uuid"].replace("-", ""), str(self.alice.uuid).replace("-", ""))
        self.assertEqual(rows[new_id]["dept_id"], 1)
        self.assertEqual(rows[new_id]["status"], "pending")
        self.assertEqual(data["dept_name"], "A")
        self.assertEqual(data["owner_name"], "alice")

    async def test_create_without_dept_rejected(self):
        self.current_user = self.nodept
        status_code, data = await self.request("POST", "/order", {
            "title": "无部门订单", "amount": "1",
        })
        self.assertEqual(status_code, 400)

    # ---- 列表：档位可见性矩阵 ----

    async def test_visibility_matrix(self):
        expectations = {
            self.alice: [1, 2],          # DEPT：部门1
            self.child: [4],             # DEPT_AND_CHILD：部门3（无子部门）
            self.bob: [3],               # SELF：仅本人
            self.custom: [3, 4, 5],      # CUSTOM：部门{2,3}
            self.admin: [1, 2, 3, 4, 5],  # ALL
        }
        for user, expected_ids in expectations.items():
            with self.subTest(user=user.name):
                self.current_user = user
                status_code, data = await self.request("GET", "/order")
                self.assertEqual(status_code, 200)
                self.assertEqual(sorted(item["id"] for item in data["items"]), expected_ids)
                self.assertEqual(data["total"], len(expected_ids))

    async def test_status_and_keyword_filters(self):
        status_code, data = await self.request("GET", "/order", query="?status=processing")
        self.assertEqual(status_code, 200)
        self.assertEqual([item["id"] for item in data["items"]], [2])

        # alice（DEPT=1）可见订单{1,2}；关键词搜索命中可见范围内的订单二
        status_code, data = await self.request("GET", "/order", query="?keyword=订单二")
        self.assertEqual(status_code, 200)
        self.assertEqual([item["id"] for item in data["items"]], [2])

    async def test_invalid_status_rejected(self):
        status_code, _ = await self.request("GET", "/order", query="?status=nope")
        self.assertEqual(status_code, 400)

    async def test_list_includes_owner_and_dept_names(self):
        status_code, data = await self.request("GET", "/order")
        by_id = {item["id"]: item for item in data["items"]}
        self.assertEqual(by_id[1]["owner_name"], "alice")
        self.assertEqual(by_id[1]["dept_name"], "A")

    async def test_permission_denied(self):
        self.current_user = self.noperm
        status_code, _ = await self.request("GET", "/order")
        self.assertEqual(status_code, 403)

    # ---- 详情 / 更新 / 删除：跨范围 404 ----

    async def test_cross_scope_detail_hidden_404(self):
        self.current_user = self.bob
        status_code, _ = await self.request("GET", "/order/1")
        self.assertEqual(status_code, 404)
        self.current_user = self.alice
        status_code, data = await self.request("GET", "/order/1")
        self.assertEqual(status_code, 200)
        self.assertEqual(data["title"], "订单一")

    async def test_update_business_fields_and_ownership_immutable(self):
        status_code, data = await self.request("PUT", "/order/1", {
            "title": "订单一改", "amount": "99.99", "status": "completed",
        })
        self.assertEqual(status_code, 200)
        rows = self._order_rows()
        self.assertEqual(rows[1]["title"], "订单一改")
        self.assertEqual(rows[1]["status"], "completed")
        # 归属字段不随更新变化
        self.assertEqual(rows[1]["owner_user_uuid"].replace("-", ""), str(self.alice.uuid).replace("-", ""))
        self.assertEqual(rows[1]["dept_id"], 1)

    async def test_update_cross_scope_404(self):
        self.current_user = self.bob
        status_code, _ = await self.request("PUT", "/order/1", {"title": "越权"})
        self.assertEqual(status_code, 404)

    async def test_delete_cross_scope_404_and_own_ok(self):
        self.current_user = self.bob
        status_code, _ = await self.request("DELETE", "/order/1")
        self.assertEqual(status_code, 404)
        status_code, _ = await self.request("DELETE", "/order/3")
        self.assertEqual(status_code, 200)
        self.assertNotIn(3, self._order_rows())

    # ---- 调岗不追溯（决策 #2） ----

    async def test_transfer_does_not_retroact(self):
        # alice 从部门1调岗到部门2：旧订单仍归部门1，按当前部门(DEPT=2)不再可见
        self.alice.dept_id = 2
        self.session.commit()
        status_code, data = await self.request("GET", "/order")
        self.assertEqual(status_code, 200)
        self.assertEqual(sorted(item["id"] for item in data["items"]), [3, 5])
        # 旧订单行上快照未变
        rows = self._order_rows()
        self.assertEqual(rows[1]["dept_id"], 1)
        # DEPT 范围下 alice 也无法通过详情触达旧订单
        status_code, _ = await self.request("GET", "/order/1")
        self.assertEqual(status_code, 404)

        # 另一个 DEPT=2 的用户同样看不到 alice 的旧订单
        self.current_user = self.custom
        status_code, _ = await self.request("GET", "/order/1")
        self.assertEqual(status_code, 404)


    # ---- 阶段三：统计与豁免查询 ----

    async def test_stats_scoped_matrix(self):
        """stats 反映各自数据范围（与服务端过滤视角一致）。"""
        expectations = {
            self.alice: (2, 300),        # DEPT=1：订单{1,2}
            self.child: (1, 400),        # DEPT_AND_CHILD=3：订单{4}
            self.bob: (1, 300),          # SELF：订单{3}
            self.custom: (3, 1200),      # CUSTOM{2,3}：订单{3,4,5}
            self.admin: (5, 1500),       # ALL
        }
        for user, (count, amount) in expectations.items():
            with self.subTest(user=user.name):
                self.current_user = user
                status_code, data = await self.request("GET", "/order/stats")
                self.assertEqual(status_code, 200)
                self.assertEqual(data["scope"], user.roles[0].data_scope.value)
                self.assertEqual(data["stats"]["total_count"], count)
                self.assertEqual(str(data["stats"]["total_amount"]), f"{amount:.2f}")
                self.assertEqual(data["global_stats"] is not None,
                                 user is self.admin)

    async def test_stats_dept_breakdown_scoped(self):
        """部门分布只含可见范围；global 视角含全部部门。"""
        self.current_user = self.alice
        status_code, data = await self.request("GET", "/order/stats")
        self.assertEqual(status_code, 200)
        self.assertEqual(
            {s["dept_name"] for s in data["stats"]["by_dept"]}, {"A"})

        self.current_user = self.admin
        _, data = await self.request("GET", "/order/stats")
        self.assertEqual(
            {s["dept_name"] for s in data["global_stats"]["by_dept"]},
            {"A", "A1", "B"})
        self.assertEqual(data["global_stats"]["total_count"], 5)

    async def test_stats_status_breakdown(self):
        self.current_user = self.admin
        status_code, data = await self.request("GET", "/order/stats")
        self.assertEqual(status_code, 200)
        by_status = {s["status"]: int(s["count"]) for s in data["stats"]["by_status"]}
        self.assertEqual(by_status, {"pending": 2, "processing": 1,
                                     "completed": 1, "cancelled": 1})

    async def test_stats_exemption_audited_for_all_scope(self):
        """ALL 档豁免查询写 exempt_query 审计（含 reason）。"""
        from console_server.model.rbac import AuthorizationAudit

        self.current_user = self.admin
        status_code, _ = await self.request("GET", "/order/stats")
        self.assertEqual(status_code, 200)
        audits = self.session.execute(
            select(AuthorizationAudit).where(
                AuthorizationAudit.action == "exempt_query")
        ).scalars().all()
        self.assertEqual(len(audits), 1)
        audit = audits[0]
        self.assertEqual(audit.target_type, "data_scope")
        self.assertEqual(audit.actor_id, self.admin.id)
        self.assertIn("order-stats", audit.after["reason"])

    async def test_stats_no_exemption_for_scoped_user(self):
        """非 ALL 档不产生豁免，也不写豁免审计。"""
        from console_server.model.rbac import AuthorizationAudit

        self.current_user = self.alice
        status_code, data = await self.request("GET", "/order/stats")
        self.assertEqual(status_code, 200)
        self.assertIsNone(data["global_stats"])
        audits = self.session.execute(
            select(AuthorizationAudit).where(
                AuthorizationAudit.action == "exempt_query")
        ).scalars().all()
        self.assertEqual(audits, [])

    async def test_stats_permission_denied(self):
        self.current_user = self.noperm
        status_code, _ = await self.request("GET", "/order/stats")
        self.assertEqual(status_code, 403)

    async def test_column_aggregate_fail_closed_without_ctx(self):
        """阶段三加固：无上下文时列聚合查询同样返回空集（fail-closed）。"""
        from console_server.core.data_scope_filter import (
            DATA_SCOPE_CTX_KEY, DATA_SCOPE_SKIP_KEY,
        )
        from sqlalchemy import func

        info = self.session.info
        info.pop(DATA_SCOPE_CTX_KEY, None)
        info.pop(DATA_SCOPE_SKIP_KEY, None)
        count = self.session.execute(
            select(func.count()).select_from(Order)
            .with_only_columns(Order.status, func.count())
            .group_by(Order.status)
        ).all()
        self.assertEqual(count, [])


if __name__ == "__main__":
    unittest.main()
