"""持久化系统通知（公告）模型。

与即时 WS 旁路通知（self-test / 用户状态提醒）不同，notices 表是
发布通知的唯一持久化来源：

- 管理员创建后 status=pending，publish_at 到期由调度任务全员广播；
- 广播完成后置为 published，前端通知详情页据此展示完整内容；
- 未发布（pending）的通知可被管理员撤销删除，已发布的保留记录。
"""

from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.sql import func

from .common import Base

NOTICE_STATUS_PENDING = "pending"
NOTICE_STATUS_PUBLISHED = "published"


class Notice(Base):
    __tablename__ = "notices"

    # 主键与 WS 推送载荷 NotificationPayload.id 保持同源，
    # 前端弹窗按钮直接用该 id 跳转通知详情页。
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    title = Column(String(100), nullable=False)
    # 完整正文，仅详情页展示；WS 推送时超长截断。
    content = Column(Text, nullable=False)
    # info / success / warning / error，与 NotificationPayload.level 对齐
    level = Column(String(16), default="info", nullable=False)
    # 计划发布时间，到期由调度任务扫描发布
    publish_at = Column(DateTime(timezone=True), nullable=False, index=True)
    # pending / published
    status = Column(
        String(16), default=NOTICE_STATUS_PENDING, nullable=False, index=True
    )
    # 实际广播时间，发布成功后回填
    published_at = Column(DateTime(timezone=True), nullable=True)
    # 发布人（账号删除后置空，保留通知本身）
    created_by_uuid = Column(
        Uuid(as_uuid=True), ForeignKey("users.uuid", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self):
        return f"<Notice(id='{self.id}', title='{self.title}', status='{self.status}')>"
