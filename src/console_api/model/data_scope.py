"""数据权限行归属 Mixin。

声明本 Mixin 的 ORM 模型自动纳入全局行级过滤
（core/data_scope_filter.py 的 with_loader_criteria 事件）：
任何 ORM 实体查询都会被强制附加数据范围条件，除非显式豁免。

业务表规范（见 docs/数据权限设计方案.md §3.4）：
- owner_user_uuid：创建人快照（SELF 档按此过滤）；
- dept_id：创建时固化的归属部门快照（调岗不追溯）。
"""

from sqlalchemy import Column, ForeignKey, Integer, Uuid
from sqlalchemy.orm import declared_attr


class DataScopedMixin:
    """传统 Column 声明风格（与 rbac.py 一致），关闭 2.0 注解扫描检查。"""

    __allow_unmapped__ = True

    @declared_attr
    def owner_user_uuid(cls):
        return Column(
            Uuid(as_uuid=True),
            ForeignKey("users.uuid", ondelete="RESTRICT"),
            nullable=False, index=True,
        )

    @declared_attr
    def dept_id(cls):
        return Column(
            Integer,
            ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=False, index=True,
        )


class DataScopedPkMixin(DataScopedMixin):
    """归属字段参与主键的变体：同一内容键可存在多个归属者的行。

    适用于内容寻址表（如 upload_files 秒传索引）：不同用户各自
    "拥有"同一内容的一行，行级过滤按数据范围裁剪可见归属者。
    owner_user_uuid 覆盖为主键列；dept_id 允许为空（无部门用户
    的行仅 SELF/ALL 档可见）。
    """

    @declared_attr
    def owner_user_uuid(cls):
        return Column(
            Uuid(as_uuid=True),
            ForeignKey("users.uuid", ondelete="RESTRICT"),
            primary_key=True,
        )

    @declared_attr
    def dept_id(cls):
        return Column(
            Integer,
            ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=True, index=True,
        )
