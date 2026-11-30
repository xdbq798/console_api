"""部门管理与角色数据范围的请求/响应模型。"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from console_server.core.data_scope import DataScope
from .common import PaginatedResponse


class DepartmentCreate(BaseModel):
    """创建部门；parent_id 为空表示创建根部门。"""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100, description="部门名称")
    parent_id: Optional[int] = Field(default=None, ge=1, description="父部门 ID")
    is_active: bool = Field(default=True, description="是否启用")


class DepartmentUpdateRequest(BaseModel):
    """更新部门；parent_id 变更表示移动子树（自动维护后代 path）。"""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100, description="部门名称")
    parent_id: Optional[int] = Field(default=None, ge=1, description="父部门 ID")
    is_active: bool = Field(default=True, description="是否启用")


class DepartmentResponse(BaseModel):
    """部门节点（树形返回时嵌套 children）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    parent_id: Optional[int] = None
    path: str = Field(description="物化路径，如 /1/5/12/")
    is_active: bool
    is_editable: bool
    is_deletable: bool
    user_count: int = Field(default=0, ge=0, description="直接归属的用户数")
    created_at: datetime
    updated_at: datetime


class DepartmentTreeNode(DepartmentResponse):
    """部门树节点；children 按树形嵌套，前端用 antd Tree 渲染。"""

    children: list["DepartmentTreeNode"] = Field(default_factory=list)


DepartmentTreeNode.model_rebuild()


class DepartmentListResponse(PaginatedResponse[DepartmentResponse]):
    """部门平铺列表分页响应。"""

    pass


class RoleDataScopeResponse(BaseModel):
    """角色数据范围配置（含 CUSTOM 档授权部门与可授予范围）。"""

    role_id: int
    data_scope: DataScope
    dept_ids: list[int] = Field(default_factory=list, description="CUSTOM 档授权部门 ID")
    grantable_scopes: list[DataScope] = Field(description="操作者可授予的范围档位")
    editable: bool = Field(description="操作者当前能否修改该角色范围")


class RoleDataScopeUpdateRequest(BaseModel):
    """更新角色数据范围；CUSTOM 档必须携带非空 dept_ids。"""

    model_config = ConfigDict(extra="forbid")

    data_scope: DataScope
    dept_ids: list[int] = Field(default_factory=list, description="CUSTOM 档授权部门 ID")
