"""部门表（物化路径树）与角色自定义数据范围关联表。"""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Boolean,
    Table,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from console_server.core.data_scope import DataScope
from .common import Base


class Department(Base):
    """部门树：path 物化路径形如 "/1/5/12/"（含自身 id，恒以 / 结尾）。

    "部门及以下" 用 path 前缀匹配（LIKE parent.path || '%'），
    比递归 CTE 简单且 O(索引)；移动子树时批量更新后代 path。
    """

    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"),
                       nullable=True, index=True)
    path = Column(String(500), nullable=False, default="/", index=True)
    is_active = Column(Boolean, default=True, nullable=False, index=True)

    is_editable = Column(Boolean, default=True, nullable=False)
    is_deletable = Column(Boolean, default=True, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # 自引用：remote_side 指向父级；children 由 backref 提供（默认懒加载）
    parent = relationship("Department", remote_side=[id], backref="children")

    def __repr__(self):
        return f"<Department(id={self.id}, name='{self.name}', path='{self.path}')>"


# CUSTOM 档角色可见的部门集合（多对多，仅 data_scope='CUSTOM' 的角色使用）
role_dept_scopes = Table(
    "role_dept_scopes",
    Base.metadata,
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("dept_id", Integer, ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True),
)


def department_path(parent_path: str, dept_id: int) -> str:
    """计算子部门物化路径；根部门 parent_path 传 "/"。"""
    return f"{parent_path}{dept_id}/"
