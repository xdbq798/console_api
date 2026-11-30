"""数据范围解析：从用户角色计算有效 DataScopeContext。

规则：
- 只统计启用状态的角色（与权限解释保持一致）；
- 任一角色为 ALL → 直接 ALL；
- 其余角色展开为部门集合取并集：DEPT 贡献用户当前部门，
  DEPT_AND_CHILD 贡献物化路径后代集合，CUSTOM 贡献授权集合；
- 只剩 SELF 角色（或部门集合为空）→ SELF（fail-closed）；
- 多档并存时标签取"最宽档"，多档并存且不止一个非 SELF 档时统一标 CUSTOM。
"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from console_server.model.department import Department
from console_server.model.rbac import Role
from .data_scope import DataScope, DataScopeContext, scope_rank

logger = logging.getLogger(__name__)


async def resolve_data_scope(user, db: AsyncSession) -> DataScopeContext:
    """从已加载角色的用户对象解析有效数据范围（不额外查询角色表）。

    Args:
        user: 已 selectinload 角色的 User（get_current_user 已预加载）。
        db: 异步会话，用于展开 DEPT_AND_CHILD 的部门后代集合。
    """
    if not user.is_active:
        return DataScopeContext(scope=DataScope.SELF, user_uuid=user.uuid)

    scopes = [role.data_scope for role in user.roles
              if role.is_active and role.data_scope is not None]
    if not scopes:
        return DataScopeContext(scope=DataScope.SELF, user_uuid=user.uuid)

    if DataScope.ALL in scopes:
        return DataScopeContext(scope=DataScope.ALL, user_uuid=user.uuid,
                                user_dept_id=user.dept_id)

    dept_ids: set[int] = set()
    labels: set[DataScope] = set()
    for role in user.roles:
        if not role.is_active or role.data_scope is None or role.data_scope is DataScope.SELF:
            continue
        labels.add(role.data_scope)
        if role.data_scope is DataScope.DEPT:
            if user.dept_id is not None:
                dept_ids.add(user.dept_id)
        elif role.data_scope is DataScope.DEPT_AND_CHILD:
            if user.dept_id is not None:
                result = await db.execute(
                    select(Department).where(Department.id == user.dept_id)
                )
                dept = result.scalar_one_or_none()
                if dept is not None:
                    result = await db.execute(
                        select(Department.id).where(Department.path.like(f"{dept.path}%"))
                    )
                    dept_ids.update(result.scalars().all())
        elif role.data_scope is DataScope.CUSTOM:
            dept_ids.update(dept.id for dept in role.dept_scopes)

    if not labels or not dept_ids:
        # 有非 SELF 角色但展开不出任何部门（如 DEPT 用户无部门）→ fail-closed
        return DataScopeContext(scope=DataScope.SELF, user_uuid=user.uuid,
                                user_dept_id=user.dept_id)

    label = labels.pop() if len(labels) == 1 else DataScope.CUSTOM
    return DataScopeContext(
        scope=label, user_uuid=user.uuid, user_dept_id=user.dept_id,
        dept_ids=tuple(sorted(dept_ids)),
    )


def scope_condition(cls, ctx: DataScopeContext):
    """生成指定实体类（DataScoped 模型）的数据范围 WHERE 条件。"""
    from sqlalchemy import true

    if ctx.scope is DataScope.ALL:
        return true()
    if ctx.scope is DataScope.SELF:
        return cls.owner_user_uuid == ctx.user_uuid
    return cls.dept_id.in_(ctx.dept_ids)
