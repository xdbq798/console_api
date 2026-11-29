"""持久化通知（公告）的请求/响应 schema。

- NoticeCreateRequest：管理员创建发布通知的请求体。
- NoticeItem / NoticeDetailResponse：列表与详情响应；id 为 uuid，
  与 WS 推送载荷 NotificationPayload.id 同源。
"""

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .common import PaginatedResponse

NoticeLevel = Literal["info", "success", "warning", "error"]
NoticeStatus = Literal["pending", "published"]


class NoticeCreateRequest(BaseModel):
    """创建发布通知；publish_at 必须晚于当前时间（接口内校验）。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100, description="通知标题")
    content: str = Field(min_length=1, description="通知正文（详情页完整展示，不限制长度；推送弹窗超 500 字截断）")
    level: NoticeLevel = Field(default="info", description="通知级别")
    publish_at: datetime = Field(description="计划发布时间（到期全员广播）")

    @field_validator("title", "content", mode="before")
    @classmethod
    def strip_text(cls, value):
        """去除标题、正文首尾空白，再由字段长度约束验证。"""
        return value.strip() if isinstance(value, str) else value


class NoticeItem(BaseModel):
    """通知列表项，不含完整正文的轻量展示。"""

    id: UUID
    title: str
    level: NoticeLevel
    status: NoticeStatus
    publish_at: datetime
    published_at: Optional[datetime] = None
    created_at: datetime
    creator_name: Optional[str] = None


class NoticeDetailResponse(NoticeItem):
    """通知详情：包含完整正文，弹窗“查看详情”跳转后展示。"""

    content: str
    updated_at: datetime


class NoticeListResponse(PaginatedResponse[NoticeItem]):
    """通知分页列表。"""
