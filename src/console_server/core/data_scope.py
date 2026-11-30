"""数据权限（Data Scope）核心模型与解析规则。

设计约定（见 docs/数据权限设计方案.md）：
- 数据范围挂在角色上（roles.data_scope），多角色取"最宽档 + 部门集合并集"；
- 档位大小：ALL > CUSTOM > DEPT_AND_CHILD > DEPT > SELF；
- fail-closed：无法确定范围时一律按 SELF（仅本人）处理。
"""

import enum
from dataclasses import dataclass, field
from uuid import UUID


class DataScope(str, enum.Enum):
    """数据范围档位；存储值与 init.sql 种子及前端展示一致。"""

    ALL = "ALL"
    CUSTOM = "CUSTOM"
    DEPT_AND_CHILD = "DEPT_AND_CHILD"
    DEPT = "DEPT"
    SELF = "SELF"


# 档位大小：数值越大可见范围越宽。CUSTOM 视为"自定义部门集合"，
# 宽度介于 ALL 与 DEPT_AND_CHILD 之间（集合可任意配置）。
DATA_SCOPE_RANK: dict[DataScope, int] = {
    DataScope.ALL: 5,
    DataScope.CUSTOM: 4,
    DataScope.DEPT_AND_CHILD: 3,
    DataScope.DEPT: 2,
    DataScope.SELF: 1,
}


def scope_rank(scope: DataScope) -> int:
    return DATA_SCOPE_RANK[scope]


@dataclass(frozen=True)
class DataScopeContext:
    """单个用户解析后的有效数据范围，供全局行级过滤使用。

    dept_ids 为"允许查看的部门集合"（DEPT_AND_CHILD/CUSTOM 为展开后的
    具体部门 id 列表；DEPT 恒等于用户当前部门）。ALL 档不使用该字段。
    """

    scope: DataScope = DataScope.SELF
    user_uuid: UUID | None = None
    user_dept_id: int | None = None
    dept_ids: tuple[int, ...] = field(default=())

    def grantable(self, target: DataScope, target_dept_ids: tuple[int, ...] = ()) -> bool:
        """校验操作者能否把目标角色设置为 target 范围（越权防护）。

        规则：ALL 操作者可设任意档；CUSTOM 档只要求授权部门集合为操作者
        可见部门集合的子集（任何带部门集合的操作者都可授予"不宽于自己"的
        CUSTOM）；其余档位不得宽于操作者档位。
        """
        if self.scope is DataScope.ALL:
            return True
        if target is DataScope.CUSTOM:
            return bool(target_dept_ids) and set(target_dept_ids).issubset(set(self.dept_ids))
        return scope_rank(target) <= scope_rank(self.scope)
