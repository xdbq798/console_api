"""订单表：第一个 DataScoped 业务数据（docs/数据权限设计方案.md §3.4）。

归属字段由 DataScopedMixin 提供：
- owner_user_uuid：创建人快照（SELF 档按此过滤）；
- dept_id：创建时固化的归属部门快照（调岗不追溯，FK RESTRICT 防误删）。

业务字段保持最小集，后续按采购业务需要扩展。
"""

from sqlalchemy import Column, DateTime, Integer, Numeric, String, Text
from sqlalchemy.sql import func

from .common import Base
from .data_scope import DataScopedMixin

# 订单状态：简单状态机，创建默认 pending
ORDER_STATUS_PENDING = "pending"
ORDER_STATUS_PROCESSING = "processing"
ORDER_STATUS_COMPLETED = "completed"
ORDER_STATUS_CANCELLED = "cancelled"
ORDER_STATUSES = (
    ORDER_STATUS_PENDING,
    ORDER_STATUS_PROCESSING,
    ORDER_STATUS_COMPLETED,
    ORDER_STATUS_CANCELLED,
)


class Order(DataScopedMixin, Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False, default=0)
    status = Column(String(20), nullable=False, default=ORDER_STATUS_PENDING, index=True)
    remark = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self):
        return f"<Order(id={self.id}, title='{self.title}', status='{self.status}')>"
