"""数据权限（Data Scope）测试：解析规则、全局过滤、豁免、部门树与角色范围接口。

使用内存 SQLite（与 test_role_crud 相同的 DatabaseAdapter 模式），
不修改业务数据；全局过滤事件在 db.database 导入时已安装。
"""

import json
import unittest
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import create_engine, event, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import Session

from console_server.api.v1.endpoints.department import router as department_router
from console_server.api.v1.endpoints.role import router as role_router
from console_server.core.data_scope import DataScope, DataScopeContext
from console_server.core.data_scope_filter import DATA_SCOPE_CTX_KEY, DATA_SCOPE_SKIP_KEY
from console_server.core.data_scope_resolve import resolve_data_scope, scope_condition
from console_server.db.database import get_db
from console_server.model.common import Base
from console_server.model.data_scope import DataScopedMixin
from console_server.model.department import Department
from console_server.model.rbac import Permission, Role, User
from console_server.utils.auth import get_current_user


class FakeOrder(DataScopedMixin, Base):
    """测试用 DataScoped 业务模型（阶段一无真实业务表）。"""

    __tablename__ = "fake_orders"
    # 复用 Mixin 的 owner_user_uuid / dept_id；补一个最小主键
    from sqlalchemy import Column, Integer, String
    id = Column(Integer, primary_key=True)
    title = Column(String(50), nullable=False)


class DatabaseAdapter:
    """将同步内存会话适配为接口使用的异步方法（同 test_role_crud）。"""

    def __init__(self, session: Session):
        self.session = session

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


def make_user(roles_spec, user_active=True):
    """roles_spec: [(role_name, data_scope, is_active), ...]"""
    roles = []
    for name, scope, active in roles_spec:
        roles.append(Role(name=name, display_name=name, is_active=active, data_scope=scope))
    user = User(uuid=uuid4(), name="u", email="u@t.io", password="x",
                is_active=user_active, roles=roles)
    return user


class GrantableLogicTest(unittest.TestCase):
    """越权防护矩阵：不能把角色范围调到比自身更宽。"""

    def test_all_operator_can_set_anything(self):
        ctx = DataScopeContext(scope=DataScope.ALL)
        for scope in DataScope:
            self.assertTrue(ctx.grantable(scope))

    def test_dept_operator_cannot_escalate(self):
        ctx = DataScopeContext(scope=DataScope.DEPT)
        self.assertTrue(ctx.grantable(DataScope.SELF))
        self.assertTrue(ctx.grantable(DataScope.DEPT))
        self.assertFalse(ctx.grantable(DataScope.DEPT_AND_CHILD))
        self.assertFalse(ctx.grantable(DataScope.CUSTOM))
        self.assertFalse(ctx.grantable(DataScope.ALL))

    def test_custom_requires_subset(self):
        ctx = DataScopeContext(scope=DataScope.CUSTOM, dept_ids=(1, 2, 3))
        self.assertTrue(ctx.grantable(DataScope.CUSTOM, (1, 2)))
        self.assertFalse(ctx.grantable(DataScope.CUSTOM, (1, 4)))
        self.assertFalse(ctx.grantable(DataScope.CUSTOM, ()))
        # DEPT_AND_CHILD 操作者可授予"自己可见部门子集"的 CUSTOM（不宽于自身）
        ctx2 = DataScopeContext(scope=DataScope.DEPT_AND_CHILD, dept_ids=(1, 2, 3))
        self.assertTrue(ctx2.grantable(DataScope.CUSTOM, (1, 2)))
        self.assertFalse(ctx2.grantable(DataScope.CUSTOM, (4,)))
        # SELF 操作者无部门集合，不能授予 CUSTOM
        ctx3 = DataScopeContext(scope=DataScope.SELF)
        self.assertFalse(ctx3.grantable(DataScope.CUSTOM, (1,)))


class ResolveScopeTest(unittest.IsolatedAsyncioTestCase):
    """多角色取最宽档 + 部门集合并集 + fail-closed。"""

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute(text_pragma())

        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.database = DatabaseAdapter(self.session)
        # 部门树：1(总部) → 2(华东) → 4(上海)；1 → 3(华北)
        self.session.add_all([
            Department(id=1, name="总部", path="/1/"),
            Department(id=2, name="华东", parent_id=1, path="/1/2/"),
            Department(id=4, name="上海", parent_id=2, path="/1/2/4/"),
            Department(id=3, name="华北", parent_id=1, path="/1/3/"),
        ])
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    async def _resolve(self, user):
        return await resolve_data_scope(user, self.database)

    async def test_no_roles_defaults_self(self):
        user = make_user([])
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.SELF)

    async def test_all_wins_over_everything(self):
        user = make_user([("r1", DataScope.SELF, True), ("r2", DataScope.ALL, True)])
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.ALL)

    async def test_dept_resolves_to_own_dept(self):
        user = make_user([("r1", DataScope.DEPT, True)])
        user.dept_id = 2
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.DEPT)
        self.assertEqual(ctx.dept_ids, (2,))

    async def test_dept_and_child_expands_descendants(self):
        user = make_user([("r1", DataScope.DEPT_AND_CHILD, True)])
        user.dept_id = 1
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.DEPT_AND_CHILD)
        self.assertEqual(set(ctx.dept_ids), {1, 2, 3, 4})

    async def test_custom_uses_authorized_set(self):
        user = make_user([("r1", DataScope.CUSTOM, True)])
        user.dept_id = None
        user.roles[0].dept_scopes = [Department(id=3, name="华北", path="/1/3/")]
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.CUSTOM)
        self.assertEqual(ctx.dept_ids, (3,))

    async def test_dept_without_dept_falls_back_to_self(self):
        user = make_user([("r1", DataScope.DEPT, True)])
        user.dept_id = None
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.SELF)

    async def test_multi_role_widest_label_with_union(self):
        user = make_user([("a", DataScope.DEPT, True), ("b", DataScope.CUSTOM, True)])
        user.dept_id = 3
        user.roles[1].dept_scopes = [Department(id=4, name="上海", path="/1/2/4/")]
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.CUSTOM)
        self.assertEqual(set(ctx.dept_ids), {3, 4})

    async def test_inactive_roles_ignored(self):
        user = make_user([("r1", DataScope.ALL, False)])
        ctx = await self._resolve(user)
        self.assertEqual(ctx.scope, DataScope.SELF)


def text_pragma():
    return "PRAGMA foreign_keys=ON"


class GlobalFilterTest(unittest.TestCase):
    """with_loader_criteria 全局过滤：fail-closed / 档位条件 / 豁免。"""

    def setUp(self):
        # 导入 db.database 即安装全局过滤事件
        import console_server.db.database  # noqa: F401
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        owner, other, stranger = uuid4(), uuid4(), uuid4()
        self.owner = owner
        self.session.add_all([
            Department(id=1, name="A", path="/1/"),
            Department(id=2, name="B", path="/2/"),
            FakeOrder(id=1, title="own", owner_user_uuid=owner, dept_id=1),
            FakeOrder(id=2, title="dept-mate", owner_user_uuid=other, dept_id=1),
            FakeOrder(id=3, title="other-dept", owner_user_uuid=stranger, dept_id=2),
        ])
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _all_titles(self):
        return sorted(o.title for o in self.session.execute(select(FakeOrder)).scalars())

    def test_no_context_returns_empty(self):
        self.assertEqual(self._all_titles(), [])

    def test_self_scope_only_own_rows(self):
        self.session.info[DATA_SCOPE_CTX_KEY] = DataScopeContext(
            scope=DataScope.SELF, user_uuid=self.owner)
        self.assertEqual(self._all_titles(), ["own"])

    def test_dept_set_scope(self):
        self.session.info[DATA_SCOPE_CTX_KEY] = DataScopeContext(
            scope=DataScope.DEPT, dept_ids=(1,))
        self.assertEqual(self._all_titles(), ["dept-mate", "own"])

    def test_all_scope_returns_everything(self):
        self.session.info[DATA_SCOPE_CTX_KEY] = DataScopeContext(
            scope=DataScope.ALL, user_uuid=self.owner)
        self.assertEqual(self._all_titles(), ["dept-mate", "other-dept", "own"])

    def test_exemption_returns_everything(self):
        self.session.info[DATA_SCOPE_SKIP_KEY] = True
        self.assertEqual(self._all_titles(), ["dept-mate", "other-dept", "own"])
        self.session.info.pop(DATA_SCOPE_SKIP_KEY)
        self.assertEqual(self._all_titles(), [])

    def test_plain_models_unaffected(self):
        # 非 DataScoped 模型不受 fail-closed 影响（RBAC 正常查询）
        self.session.add(Role(name="r", display_name="r"))
        self.session.commit()
        self.assertEqual(
            len(list(self.session.execute(select(Role)).scalars())), 1)


class DepartmentApiTest(unittest.IsolatedAsyncioTestCase):
    """部门树 CRUD：path 维护、移动子树、删除保护。"""

    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute(text_pragma())

        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.database = DatabaseAdapter(self.session)
        self.session.add_all([
            Department(id=1, name="总部", path="/1/", is_editable=True, is_deletable=True),
            Department(id=2, name="华东", parent_id=1, path="/1/2/"),
            Department(id=3, name="上海", parent_id=2, path="/1/2/3/"),
        ])
        self.session.commit()
        self.admin = User(uuid=uuid4(), name="admin", email="a@t.io", password="x",
                          is_active=True,
                          roles=[Role(name="admin", is_active=True,
                                      permissions=[Permission(name="api:*")])])
        self.app = FastAPI()
        self.app.include_router(department_router, prefix="/api/v1")
        self.app.include_router(role_router, prefix="/api/v1")

        async def override_db():
            yield self.database

        self.app.dependency_overrides[get_db] = override_db
        self.app.dependency_overrides[get_current_user] = lambda: self.admin

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    async def request(self, method, path, body=None):
        from starlette.testclient import TestClient
        with TestClient(self.app) as client:
            response = client.request(
                method, f"/api/v1{path}",
                json=body if body is not None else None,
            )
        return response.status_code, response.json()

    async def test_tree_returns_nested(self):
        status_code, data = await self.request("GET", "/department/tree")
        self.assertEqual(status_code, 200)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "总部")
        self.assertEqual(data[0]["children"][0]["name"], "华东")
        self.assertEqual(data[0]["children"][0]["children"][0]["name"], "上海")

    async def test_create_root_assigns_path(self):
        status_code, _ = await self.request(
            "POST", "/department/create", {"name": "新根部门"})
        self.assertEqual(status_code, 200)
        dept = self.session.query(Department).filter(Department.name == "新根部门").one()
        self.assertEqual(dept.path, f"/{dept.id}/")

    async def test_create_child_uses_parent_path(self):
        status_code, _ = await self.request(
            "POST", "/department/create", {"name": "苏州", "parent_id": 2})
        self.assertEqual(status_code, 200)
        dept = self.session.query(Department).filter(Department.name == "苏州").one()
        self.assertEqual(dept.path, f"/1/2/{dept.id}/")

    async def test_move_updates_descendant_paths(self):
        # 把 2(华东,子树含3) 移到新建根部门 4 下
        status_code, _ = await self.request(
            "POST", "/department/create", {"name": "华南"})
        self.assertEqual(status_code, 200)
        south = self.session.query(Department).filter(Department.name == "华南").one()
        status_code, _ = await self.request(
            "PUT", f"/department/2/update",
            {"name": "华东", "parent_id": south.id, "is_active": True})
        self.assertEqual(status_code, 200)
        east = self.session.get(Department, 2)
        shanghai = self.session.get(Department, 3)
        self.assertEqual(east.path, f"/{south.id}/2/")
        self.assertEqual(shanghai.path, f"/{south.id}/2/3/")
        self.assertEqual(east.parent_id, south.id)

    async def test_move_under_descendant_rejected(self):
        status_code, data = await self.request(
            "PUT", "/department/1/update",
            {"name": "总部", "parent_id": 3, "is_active": True})
        self.assertEqual(status_code, 400)

    async def test_delete_with_children_rejected(self):
        status_code, data = await self.request("DELETE", "/department/1/remove")
        self.assertEqual(status_code, 409)
        self.assertEqual(data["detail"]["code"], "department_has_children")

    async def test_delete_leaf_ok(self):
        status_code, _ = await self.request("DELETE", "/department/3/remove")
        self.assertEqual(status_code, 200)
        self.assertIsNone(self.session.get(Department, 3))


class RoleDataScopeApiTest(unittest.IsolatedAsyncioTestCase):
    """角色数据范围接口：越权防护 + 审计。"""

    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute(text_pragma())

        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.database = DatabaseAdapter(self.session)
        self.session.add_all([
            Department(id=1, name="A", path="/1/"),
            Department(id=2, name="B", path="/2/"),
        ])
        self.session.commit()
        # 操作者：DEPT_AND_CHILD 范围（不可设 ALL/CUSTOM）
        self.manager = User(uuid=uuid4(), name="mgr", email="m@t.io", password="x",
                            is_active=True, dept_id=1,
                            roles=[Role(name="mgr", is_active=True, data_scope=DataScope.DEPT_AND_CHILD,
                                        permissions=[
                                            Permission(name="api:role:read"),
                                            Permission(name="api:role:assign-scope"),
                                        ])])
        self.app = FastAPI()
        self.app.include_router(role_router, prefix="/api/v1")

        async def override_db():
            yield self.database

        self.app.dependency_overrides[get_db] = override_db
        self.app.dependency_overrides[get_current_user] = lambda: self.manager

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    async def request(self, method, path, body=None):
        from starlette.testclient import TestClient
        with TestClient(self.app) as client:
            response = client.request(method, f"/api/v1{path}",
                                      json=body if body is not None else None)
        return response.status_code, response.json()

    def _make_role(self, role_id, scope=DataScope.SELF):
        role = Role(id=role_id, name=f"custom{role_id}", display_name=f"角色{role_id}",
                    is_active=True, is_editable=True, is_deletable=True, data_scope=scope)
        self.session.add(role)
        self.session.commit()
        return role

    async def test_get_returns_grantable_scopes(self):
        self._make_role(10)
        status_code, data = await self.request("GET", "/role/10/data-scope")
        self.assertEqual(status_code, 200)
        self.assertEqual(data["data_scope"], "SELF")
        self.assertEqual(data["grantable_scopes"], ["SELF", "DEPT", "DEPT_AND_CHILD"])
        self.assertTrue(data["editable"])

    async def test_update_within_range_ok(self):
        self._make_role(10)
        status_code, _ = await self.request(
            "PUT", "/role/10/data-scope", {"data_scope": "DEPT_AND_CHILD"})
        self.assertEqual(status_code, 200)
        self.assertEqual(self.session.get(Role, 10).data_scope, DataScope.DEPT_AND_CHILD)

    async def test_escalation_rejected(self):
        self._make_role(10)
        status_code, _ = await self.request(
            "PUT", "/role/10/data-scope", {"data_scope": "ALL"})
        self.assertEqual(status_code, 403)

    async def test_custom_without_subset_rejected(self):
        # 操作者 DEPT_AND_CHILD(部门1及以下={1})；申请 CUSTOM 含部门2 → 越权
        self._make_role(10)
        status_code, _ = await self.request(
            "PUT", "/role/10/data-scope",
            {"data_scope": "CUSTOM", "dept_ids": [2]})
        self.assertEqual(status_code, 403)

    async def test_custom_with_subset_ok_and_audited(self):
        from console_server.model.rbac import AuthorizationAudit
        self._make_role(10)
        status_code, _ = await self.request(
            "PUT", "/role/10/data-scope",
            {"data_scope": "CUSTOM", "dept_ids": [1]})
        self.assertEqual(status_code, 200)
        role = self.session.get(Role, 10)
        self.assertEqual(role.data_scope, DataScope.CUSTOM)
        self.assertEqual([d.id for d in role.dept_scopes], [1])
        audits = self.session.query(AuthorizationAudit).filter(
            AuthorizationAudit.action == "assign-scope").all()
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0].before["data_scope"], "SELF")
        self.assertEqual(audits[0].after["data_scope"], "CUSTOM")


if __name__ == "__main__":
    unittest.main()
