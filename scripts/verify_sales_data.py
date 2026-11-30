"""销售种子数据校验脚本：数据完整性 + 权限完整性 + 可见性矩阵。

可见性校验走项目真实链路：resolve_data_scope 解析上下文 → set_data_scope_ctx
写入会话 → with_loader_criteria 全局过滤生效（与线上请求完全一致的路径），
不做任何手动 WHERE 模拟。完整性检查通过显式豁免 API 绕过过滤（离线校验）。
"""

import asyncio
import os
import sys
from pathlib import Path

os.environ.setdefault("ENV", "dev")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from console_server.core.data_scope import DataScope
from console_server.core.data_scope_filter import (
    data_scope_exemption, set_data_scope_ctx)
from console_server.core.data_scope_resolve import resolve_data_scope
from console_server.db.database import AsyncSessionLocal
from console_server.model.department import Department
from console_server.model.order import Order, ORDER_STATUSES
from console_server.model.rbac import Role, User
from console_server.utils.auth import pwd_context

SALES_EMAILS = [
    "sales.director@example.com", "sales.m1@example.com", "sales.m2@example.com",
    "sales.zhou@example.com", "sales.wu@example.com",
    "sales.zheng@example.com", "sales.feng@example.com", "sales.ops@example.com",
]

# 预期可见性矩阵（由数据布局推导）：
#   沈云舟 DEPT_AND_CHILD(销售中心) → 2/3/4/5 全部订单 = 19
#   林嘉树 DEPT(一部=3)  → 周3 + 吴3 + 林2 = 8
#   何静仪 DEPT(二部=4)  → 郑3 + 冯3 + 何2 = 8
#   专员×4 SELF → 各自 3 条
#   陈知遥 CUSTOM{3,4,5} → 一部 6 + 二部 6 + 经理 4 = 16（不含销售中心 3 条）
EXPECTED_VISIBLE = {
    "sales.director@example.com": (19, DataScope.DEPT_AND_CHILD),
    "sales.m1@example.com": (8, DataScope.DEPT),
    "sales.m2@example.com": (8, DataScope.DEPT),
    "sales.zhou@example.com": (3, DataScope.SELF),
    "sales.wu@example.com": (3, DataScope.SELF),
    "sales.zheng@example.com": (3, DataScope.SELF),
    "sales.feng@example.com": (3, DataScope.SELF),
    "sales.ops@example.com": (16, DataScope.CUSTOM),
    "admin@example.com": (19, DataScope.ALL),
}

EXPECTED_ROLE_PERMS = {
    "sales_director": ("DEPT_AND_CHILD",
                       {"api:order:read", "api:order:create", "api:order:update",
                        "api:order:delete", "menu:order"}),
    "sales_manager": ("DEPT",
                      {"api:order:read", "api:order:create", "api:order:update",
                       "menu:order"}),
    "sales_rep": ("SELF",
                  {"api:order:read", "api:order:create", "menu:order"}),
    "sales_ops": ("CUSTOM",
                  {"api:order:read", "menu:order"}),
}

failures: list[str] = []


def check(ok: bool, msg: str):
    print(("  PASS  " if ok else "  FAIL  ") + msg)
    if not ok:
        failures.append(msg)


async def main():
    async with AsyncSessionLocal() as db:
        # ============ 1. 数据完整性（显式豁免，离线校验场景） ============
        print("[1] 数据完整性（data_scope_exemption 豁免）")
        with data_scope_exemption(db, "seed-verify: offline integrity check"):
            dept_rows = (await db.execute(select(Department))).scalars().all()
            dept_by_id = {d.id: d for d in dept_rows}
            ok = True
            for d in dept_rows:
                if d.id == 1:
                    ok = ok and d.path == "/1/" and d.parent_id is None
                else:
                    parent = dept_by_id.get(d.parent_id)
                    ok = ok and parent is not None and d.path == f"{parent.path}{d.id}/"
            check(ok, "departments.path 与 parent 链一致（销售中心/一部/二部/支持组）")

            rows = (await db.execute(
                select(Order, User).join(User, User.uuid == Order.owner_user_uuid)
            )).all()
            check(len(rows) == 19, f"orders 共 19 条（实际 {len(rows)}）")
            check(all(o.dept_id == u.dept_id for o, u in rows),
                  "所有订单 dept_id 快照与创建人部门一致")
            check(all(o.status in ORDER_STATUSES for o, _ in rows),
                  "订单 status 均为合法状态机值")
            check(all(u.dept_id is not None for _, u in rows),
                  "订单创建人均已归属部门")

            orphans = (await db.execute(
                select(func.count()).select_from(Order)
                .outerjoin(User, User.uuid == Order.owner_user_uuid)
                .where(User.id.is_(None))
            )).scalar()
            check(orphans == 0, "orders.owner_user_uuid 无孤儿引用")
            orphans = (await db.execute(
                select(func.count()).select_from(Order)
                .outerjoin(Department, Department.id == Order.dept_id)
                .where(Department.id.is_(None))
            )).scalar()
            check(orphans == 0, "orders.dept_id 无孤儿引用")

            ops_role = (await db.execute(
                select(Role).where(Role.name == "sales_ops"))).scalar_one()
            check(ops_role.data_scope == DataScope.CUSTOM.value
                  and {d.id for d in ops_role.dept_scopes} == {3, 4, 5},
                  "sales_ops 为 CUSTOM 且授权部门 = {销售一部, 销售二部, 销售支持组}")
            other_custom = (await db.execute(
                select(Role.name).join(Role.dept_scopes.of_type(Department))
                .where(Role.name != "sales_ops")
            )).all()
            check(not other_custom, "无其他角色残留 CUSTOM 部门授权")

            sample = (await db.execute(
                select(User).where(User.email == "sales.zhou@example.com")
            )).scalar_one()
            check(pwd_context.verify("password123", sample.password),
                  "销售测试账号密码哈希与 password123 匹配")

        # ============ 2. 权限完整性 ============
        print("[2] 权限完整性")
        roles = (await db.execute(
            select(Role).options(selectinload(Role.permissions))
            .where(Role.name.in_(EXPECTED_ROLE_PERMS))
        )).scalars().all()
        for r in roles:
            expected_scope, expected_perms = EXPECTED_ROLE_PERMS[r.name]
            got = {p.name for p in r.permissions}
            check(r.data_scope == expected_scope and got == expected_perms,
                  f"{r.display_name}({r.data_scope}) 范围与权限集 = 预期 "
                  f"({sorted(got - expected_perms)} 多 / "
                  f"{sorted(expected_perms - got)} 少)")

        # ============ 3. 可见性矩阵（真实全局过滤链路） ============
        print("[3] 数据权限可见性矩阵（resolve_data_scope → set_data_scope_ctx → 全局过滤）")
        users = (await db.execute(
            select(User)
            .options(selectinload(User.roles).selectinload(Role.dept_scopes))
            .where(User.email.in_(EXPECTED_VISIBLE))
        )).scalars().all()

        for u in users:
            ctx = await resolve_data_scope(u, db)
            expected_n, expected_scope = EXPECTED_VISIBLE[u.email]
            set_data_scope_ctx(db, ctx)
            visible_orders = (await db.execute(
                select(Order).order_by(Order.id))).scalars().all()
            check(len(visible_orders) == expected_n and ctx.scope is expected_scope,
                  f"{u.name} <{u.email}> scope={ctx.scope.value} "
                  f"dept_ids={sorted(ctx.dept_ids)} 可见 {len(visible_orders)}"
                  f"/{expected_n}")

            if ctx.scope is DataScope.SELF:
                check(all(o.owner_user_uuid == u.uuid for o in visible_orders),
                      f"{u.name} SELF 档可见订单全部归属本人")
            elif ctx.scope is not DataScope.ALL:
                check(all(o.dept_id in set(ctx.dept_ids) for o in visible_orders),
                      f"{u.name} 可见订单的归属部门 ⊆ 授权部门集合")

        # fail-closed：清除上下文后 DataScoped 查询必须为空集
        set_data_scope_ctx_ok = db.info.get("data_scope_ctx")
        db.sync_session.info.pop("data_scope_ctx", None)
        n = len((await db.execute(select(Order))).scalars().all())
        check(n == 0, "fail-closed：无上下文查询 orders 返回空集")

    print()
    if failures:
        print(f"校验未通过：{len(failures)} 项失败")
        sys.exit(1)
    print("全部校验通过 ✅")


if __name__ == "__main__":
    asyncio.run(main())
