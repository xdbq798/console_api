"""销售角色与订单测试数据种子脚本（幂等，可重复执行）。

依据 docs/数据权限设计方案.md：
- 部门树：总部(1) → 销售中心(2) → {销售一部(3), 销售二部(4), 销售支持组(5)}
- 角色（挂 roles.data_scope）：
    sales_director 销售总监   DEPT_AND_CHILD  订单 CRUD + 菜单
    sales_manager  销售部经理 DEPT            订单 增改查 + 菜单
    sales_rep      销售专员   SELF            订单 增查 + 菜单
    sales_ops      销售运营   CUSTOM(一部/二部/支持组) 订单查 + 菜单
- 用户：8 名销售成员，密码统一 password123（bcrypt，与现有测试账号一致）
- 订单：owner_user_uuid + dept_id 创建时快照固化，调岗不追溯
"""

import asyncio
import sys
from pathlib import Path

import asyncpg
from passlib.context import CryptContext

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
PASSWORD_HASH = pwd_context.hash("password123")

DSN = "postgresql://postgres:123456@localhost:5432/console_local_db"

DEPARTMENTS = [
    (2, "销售中心", 1, "/1/2/"),
    (3, "销售一部", 2, "/1/2/3/"),
    (4, "销售二部", 2, "/1/2/4/"),
    (5, "销售支持组", 2, "/1/2/5/"),
]

# (name, display_name, description, data_scope, is_editable, is_deletable)
ROLES = [
    ("sales_director", "销售总监", "销售条线负责人：本部门及以下订单可见", "DEPT_AND_CHILD", True, True),
    ("sales_manager", "销售部经理", "销售部门主管：本部门订单可见", "DEPT", True, True),
    ("sales_rep", "销售专员", "销售人员：仅本人创建的订单可见", "SELF", True, True),
    ("sales_ops", "销售运营", "销售运营：CUSTOM 授权部门（一/二部、支持组）订单可见", "CUSTOM", True, True),
]

# role -> (permissions, custom 部门名集合)
ROLE_GRANTS = {
    "sales_director": (["api:order:read", "api:order:create", "api:order:update",
                        "api:order:delete", "menu:order"], ()),
    "sales_manager": (["api:order:read", "api:order:create", "api:order:update",
                       "menu:order"], ()),
    "sales_rep": (["api:order:read", "api:order:create", "menu:order"], ()),
    "sales_ops": (["api:order:read", "menu:order"], ("销售一部", "销售二部", "销售支持组")),
}

# (name, email, dept 名, 角色列表)
USERS = [
    ("沈云舟", "sales.director@example.com", "销售中心", ["sales_director"]),
    ("林嘉树", "sales.m1@example.com", "销售一部", ["sales_manager"]),
    ("何静仪", "sales.m2@example.com", "销售二部", ["sales_manager"]),
    ("周子昂", "sales.zhou@example.com", "销售一部", ["sales_rep"]),
    ("吴晓萌", "sales.wu@example.com", "销售一部", ["sales_rep"]),
    ("郑一鸣", "sales.zheng@example.com", "销售二部", ["sales_rep"]),
    ("冯蕾", "sales.feng@example.com", "销售二部", ["sales_rep"]),
    ("陈知遥", "sales.ops@example.com", "销售中心", ["sales_ops"]),
]

# (owner email, title, amount, status, remark)
ORDERS = [
    ("sales.zhou@example.com", "星辰科技-年度软件授权续约", 128000.00, "completed", "销售人员：周子昂（销售一部）"),
    ("sales.zhou@example.com", "蓝海物流-仓储系统二期", 86500.00, "processing", "销售人员：周子昂（销售一部）"),
    ("sales.zhou@example.com", "远航传媒-数据大屏采购", 42000.00, "pending", "销售人员：周子昂（销售一部）"),
    ("sales.wu@example.com", "恒信银行-风控接口扩容", 156000.00, "processing", "销售人员：吴晓萌（销售一部）"),
    ("sales.wu@example.com", "悦榕酒店-会员小程序开发", 73800.00, "completed", "销售人员：吴晓萌（销售一部）"),
    ("sales.wu@example.com", "青云资本-行情终端订阅", 39800.00, "cancelled", "销售人员：吴晓萌（销售一部）"),
    ("sales.zheng@example.com", "铁工机械-设备物联网改造", 210000.00, "processing", "销售人员：郑一鸣（销售二部）"),
    ("sales.zheng@example.com", "绿源农业-溯源平台建设", 96500.00, "completed", "销售人员：郑一鸣（销售二部）"),
    ("sales.zheng@example.com", "南山医院-预约系统升级", 58200.00, "pending", "销售人员：郑一鸣（销售二部）"),
    ("sales.feng@example.com", "海联航运-调度中心项目", 178000.00, "completed", "销售人员：冯蕾（销售二部）"),
    ("sales.feng@example.com", "西谷电子-产线检测系统", 82400.00, "pending", "销售人员：冯蕾（销售二部）"),
    ("sales.feng@example.com", "宏图教育-在线课堂扩容", 31600.00, "cancelled", "销售人员：冯蕾（销售二部）"),
    ("sales.m1@example.com", "销售一部-重点客户框架协议", 320000.00, "processing", "部门经理：林嘉树（销售一部）"),
    ("sales.m1@example.com", "销售一部-Q4 冲刺专项采购", 98000.00, "pending", "部门经理：林嘉树（销售一部）"),
    ("sales.m2@example.com", "销售二部-重点客户框架协议", 288000.00, "completed", "部门经理：何静仪（销售二部）"),
    ("sales.m2@example.com", "销售二部-Q4 冲刺专项采购", 112000.00, "processing", "部门经理：何静仪（销售二部）"),
    ("sales.director@example.com", "销售中心-大区联营试点合同", 500000.00, "processing", "销售总监：沈云舟（销售中心）"),
    ("sales.director@example.com", "销售中心-年度渠道返点结算", 150000.00, "completed", "销售总监：沈云舟（销售中心）"),
    ("sales.ops@example.com", "销售运营-数据看板服务采购", 46000.00, "completed", "销售运营：陈知遥（销售中心）"),
]


async def main():
    conn = await asyncpg.connect(DSN)
    try:
        async with conn.transaction():
            # 1. 部门树（固定 id，幂等）
            await conn.executemany(
                "INSERT INTO departments (id, name, parent_id, path) "
                "VALUES ($1, $2, $3, $4) ON CONFLICT (id) DO NOTHING",
                DEPARTMENTS,
            )
            dept_id_by_name = dict(await conn.fetch(
                "SELECT name, id FROM departments"))

            # 2. 角色 + data_scope
            for name, display, desc, scope, editable, deletable in ROLES:
                await conn.execute(
                    "INSERT INTO roles (name, display_name, description, is_active, "
                    "is_editable, is_deletable, data_scope) "
                    "VALUES ($1, $2, $3, TRUE, $4, $5, $6::VARCHAR) "
                    "ON CONFLICT (name) DO NOTHING",
                    name, display, desc, editable, deletable, scope)
            role_id_by_name = dict(await conn.fetch("SELECT name, id FROM roles"))

            # 3. 角色权限授权 + CUSTOM 部门集合
            for role_name, (perm_names, dept_names) in ROLE_GRANTS.items():
                role_id = role_id_by_name[role_name]
                for perm in perm_names:
                    await conn.execute(
                        "INSERT INTO role_permissions (role_id, permission_id) "
                        "SELECT $1::int, id FROM permissions WHERE name = $2 "
                        "ON CONFLICT DO NOTHING",
                        role_id, perm)
                if dept_names:
                    for dn in dept_names:
                        await conn.execute(
                            "INSERT INTO role_dept_scopes (role_id, dept_id) "
                            "VALUES ($1, $2) ON CONFLICT DO NOTHING",
                            role_id, dept_id_by_name[dn])

            # 4. 销售用户（密码统一 password123）+ 归属部门 + 角色
            user_uuid_by_email = {}
            for name, email, dept_name, role_names in USERS:
                row = await conn.fetchrow(
                    "INSERT INTO users (name, email, password, description, is_active, "
                    "is_editable, is_deletable, dept_id) "
                    "VALUES ($1, $2, $3, $4, TRUE, TRUE, TRUE, $5) "
                    "ON CONFLICT (email) DO NOTHING RETURNING uuid",
                    name, email, PASSWORD_HASH, f"销售体系测试账号（{dept_name}）",
                    dept_id_by_name[dept_name])
                if row is None:
                    row = await conn.fetchrow(
                        "SELECT uuid FROM users WHERE email = $1", email)
                    await conn.execute(
                        "UPDATE users SET dept_id = $1 WHERE uuid = $2",
                        dept_id_by_name[dept_name], row["uuid"])
                user_uuid_by_email[email] = row["uuid"]
                for role_name in role_names:
                    await conn.execute(
                        "INSERT INTO user_roles (user_id, role_id) "
                        "SELECT u.id, $1::int FROM users u WHERE u.uuid = $2::uuid "
                        "ON CONFLICT DO NOTHING",
                        role_id_by_name[role_name], row["uuid"])

            # 5. 订单：dept_id 取创建人当前部门快照
            dept_of_user = dict(await conn.fetch(
                "SELECT email, dept_id FROM users WHERE email = ANY($1)",
                list(user_uuid_by_email)))
            inserted = 0
            for email, title, amount, status, remark in ORDERS:
                new = await conn.execute(
                    "INSERT INTO orders (owner_user_uuid, dept_id, title, amount, "
                    "status, remark) "
                    "SELECT $1::uuid, $2::int, $3::varchar, $4::numeric, "
                    "$5::varchar, $6::text WHERE NOT EXISTS ("
                    "  SELECT 1 FROM orders o WHERE o.owner_user_uuid = $1::uuid "
                    "  AND o.title = $3::varchar)",
                    user_uuid_by_email[email], dept_of_user[email],
                    title, amount, status, remark)
                inserted += new.split()[-1] == "1" and 1 or 0
        print(f"种子数据写入完成，本次新增订单 {inserted} 条")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
