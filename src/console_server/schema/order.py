"""订单接口的请求/响应模型。"""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from console_server.model.order import ORDER_STATUSES

OrderStatus = Literal["pending", "processing", "completed", "cancelled"]


class OrderCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="订单标题")
    amount: Decimal = Field(ge=0, decimal_places=2, description="订单金额（元）")
    status: OrderStatus = Field(default="pending", description="订单状态")
    remark: str | None = Field(default=None, max_length=2000, description="备注")


class OrderUpdateRequest(BaseModel):
    """仅业务字段可更新；归属字段（owner/dept）创建时固化不可变。"""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    amount: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    status: OrderStatus | None = None
    remark: str | None = Field(default=None, max_length=2000)


class OrderItem(BaseModel):
    id: int
    title: str
    amount: Decimal
    status: str
    remark: str | None = None
    owner_user_uuid: str
    owner_name: str | None = None
    dept_id: int
    dept_name: str | None = None
    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    items: list[OrderItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class OrderStats(BaseModel):
    """一组订单聚合统计（范围内视角或豁免后的全局视角）。"""

    total_count: int = Field(description="订单总数")
    total_amount: Decimal = Field(description="订单总金额（元）")
    by_status: list["OrderStatusStat"] = Field(description="按状态分布")
    by_dept: list["OrderDeptStat"] = Field(description="按部门分布")


class OrderStatusStat(BaseModel):
    status: str
    count: int
    total_amount: Decimal


class OrderDeptStat(BaseModel):
    dept_id: int
    dept_name: str | None = None
    count: int
    total_amount: Decimal


OrderStats.model_rebuild()


class OrderStatsResponse(BaseModel):
    """订单统计响应（设计方案 §7 阶段三：管理员 dashboard 豁免查询）。

    - `stats`：当前数据范围内的统计（无需豁免，与服务端过滤视角一致）；
    - `global_stats`：全公司统计，仅 ALL 档提供——通过显式豁免查询取得，
      每次调用在 authorization_audits 留一条 exempt_query 审计（含 reason）。
    """

    scope: str = Field(description="生效的数据范围档位")
    stats: OrderStats
    global_stats: OrderStats | None = Field(
        default=None, description="全局统计；仅数据范围为 ALL 的用户可得（豁免查询）"
    )
