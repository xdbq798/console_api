"""订单接口：第一个接入数据权限的业务资源（设计方案 §7 阶段二/三）。

要点：
- 读接口零 scope 代码：select(Order) 由 core/data_scope_filter 全局注入
  行级过滤（ALL/DEPT/DEPT_AND_CHILD/CUSTOM/SELF 自动生效）；
- 写接口在创建时快照归属字段（owner_user_uuid + dept_id），此后不可变；
- 跨范围访问表现为 404（对不可见数据隐藏其存在，与列表行为一致）；
- 分页 count 用窗口函数，保证全局过滤同样作用于总数；
- 统计接口（阶段三）：范围内统计同样零 scope 代码；ALL 档的全局统计
  走显式豁免上下文（reason + authorization_audits 审计，§4.4）。
"""

import math
from decimal import Decimal
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from console_server.core.constants import ORDER_PATH
from console_server.core.data_scope import DataScope, DataScopeContext
from console_server.core.data_scope_filter import (
    audit_data_scope_exemption,
    data_scope_exemption,
)
from console_server.db import database
from console_server.model.department import Department
from console_server.model.order import ORDER_STATUSES, Order
from console_server.model.rbac import User
from console_server.schema.common import SuccessResponse
from console_server.schema.order import (
    OrderCreateRequest,
    OrderDeptStat,
    OrderItem,
    OrderListResponse,
    OrderStats,
    OrderStatsResponse,
    OrderStatusStat,
    OrderUpdateRequest,
)
from console_server.utils.auth import get_current_user, require_data_permission

router = APIRouter(prefix=f"/{ORDER_PATH}", tags=[ORDER_PATH])

log = logger.bind(log_source="order")


def _order_item(order: Order, owner_name: str | None, dept_name: str | None) -> OrderItem:
    return OrderItem(
        id=cast(int, order.id),
        title=cast(str, order.title),
        amount=cast(int, order.amount),
        status=cast(str, order.status),
        remark=order.remark,
        owner_user_uuid=str(order.owner_user_uuid),
        owner_name=owner_name,
        dept_id=cast(int, order.dept_id),
        dept_name=dept_name,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


@router.get(
    "",
    summary="订单列表",
    description="分页返回当前数据范围内可见的订单；按创建时间倒序",
    response_model=OrderListResponse,
)
async def list_orders(
    scope: DataScopeContext = Depends(require_data_permission(ORDER_PATH, "read")),
    db: AsyncSession = Depends(database.get_db),
    page: int = Query(1, ge=1, description="页码，从1开始"),
    page_size: int = Query(20, ge=1, le=200, description="每页数量"),
    status_filter: str | None = Query(None, alias="status", description="按状态过滤"),
    keyword: str | None = Query(None, max_length=200, description="按标题模糊搜索"),
) -> OrderListResponse:
    conditions = []
    if status_filter:
        if status_filter not in ORDER_STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="无效的订单状态")
        conditions.append(Order.status == status_filter)
    if keyword:
        conditions.append(Order.title.like(f"%{keyword}%"))

    # 窗口函数 count() over()：全局行级过滤对实体查询生效，
    # 分页总数与可见行天然一致（普通 count 子查询不会被过滤命中）
    result = await db.execute(
        select(Order, User.name, Department.name,
               func.count().over().label("total_count"))
        .outerjoin(User, Order.owner_user_uuid == User.uuid)
        .outerjoin(Department, Order.dept_id == Department.id)
        .where(*conditions)
        .order_by(Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = result.all()
    total = rows[0].total_count if rows else 0
    items = [_order_item(order, owner_name, dept_name)
             for order, owner_name, dept_name, _ in rows]
    return OrderListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total else 0,
    )


async def _aggregate_stats(db: AsyncSession) -> OrderStats:
    """聚合当前范围内可见订单：按状态、按部门（全局过滤对列选择自动生效）。"""
    status_rows = (await db.execute(
        select(Order.status, func.count(), func.sum(Order.amount))
        .group_by(Order.status)
    )).all()
    by_status = [
        OrderStatusStat(status=row_status, count=count,
                        total_amount=amount if amount is not None else Decimal("0"))
        for row_status, count, amount in status_rows
    ]

    dept_rows = (await db.execute(
        select(Order.dept_id, Department.name, func.count(), func.sum(Order.amount))
        .outerjoin(Department, Order.dept_id == Department.id)
        .group_by(Order.dept_id, Department.name)
    )).all()
    by_dept = [
        OrderDeptStat(dept_id=dept_id, dept_name=dept_name, count=count,
                      total_amount=amount if amount is not None else Decimal("0"))
        for dept_id, dept_name, count, amount in dept_rows
    ]
    by_dept.sort(key=lambda s: (s.total_amount, s.count), reverse=True)

    return OrderStats(
        total_count=sum(s.count for s in by_status),
        total_amount=sum(s.total_amount for s in by_status),
        by_status=by_status,
        by_dept=by_dept,
    )


@router.get(
    "/stats",
    summary="订单统计",
    description=(
        "返回当前数据范围内的订单聚合统计；数据范围为 ALL 的用户额外获得"
        "全公司统计（global_stats）——该部分通过显式豁免查询取得，"
        "每次调用写一条 exempt_query 审计（设计方案 §4.4）"
    ),
    response_model=OrderStatsResponse,
)
async def order_stats(
    scope: DataScopeContext = Depends(require_data_permission(ORDER_PATH, "read")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db),
) -> OrderStatsResponse:
    # 范围内统计：全局过滤自动注入（含列选择聚合，阶段三已加固），零 scope 代码
    stats = await _aggregate_stats(db)

    global_stats: OrderStats | None = None
    if scope.scope is DataScope.ALL:
        # 全局统计走显式豁免（决策 #4）：不是隐式开关，退出即还原；
        # reason 落 authorization_audits（target_type='data_scope'）
        reason = f"order-stats: admin dashboard (actor={current_user.name})"
        with data_scope_exemption(db, reason):
            global_stats = await _aggregate_stats(db)
        audit_data_scope_exemption(db, current_user.id, reason)
        await db.commit()
        log.info(f"全局订单统计已生成（豁免查询已审计）：actor={current_user.name}")

    return OrderStatsResponse(
        scope=scope.scope.value,
        stats=stats,
        global_stats=global_stats,
    )


async def _fetch_order_with_names(
    db: AsyncSession, order_id: int
) -> tuple[Order, str | None, str | None] | None:
    """按主键取订单及归属名称；全局过滤使跨范围访问同样返回 None（404）。"""
    result = await db.execute(
        select(Order, User.name, Department.name)
        .outerjoin(User, Order.owner_user_uuid == User.uuid)
        .outerjoin(Department, Order.dept_id == Department.id)
        .where(Order.id == order_id)
    )
    return result.first()


@router.get(
    "/{order_id}",
    summary="订单详情",
    description="获取订单完整信息；仅数据范围内可见的订单可访问",
    response_model=OrderItem,
)
async def read_order(
    order_id: int = Path(ge=1),
    scope: DataScopeContext = Depends(require_data_permission(ORDER_PATH, "read")),
    db: AsyncSession = Depends(database.get_db),
) -> OrderItem:
    row = await _fetch_order_with_names(db, order_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")
    order, owner_name, dept_name = row
    return _order_item(order, owner_name, dept_name)


@router.post(
    "",
    summary="创建订单",
    description="创建订单；归属字段（创建人/部门）取当前用户快照固化，需归属部门",
    response_model=OrderItem,
)
async def create_order(
    body: OrderCreateRequest,
    scope: DataScopeContext = Depends(require_data_permission(ORDER_PATH, "create")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db),
) -> OrderItem:
    if current_user.dept_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前用户未归属任何部门，无法创建订单；请联系管理员分配部门",
        )
    order = Order(
        title=body.title,
        amount=body.amount,
        status=body.status,
        remark=body.remark,
        # 归属快照（决策 #2）：创建时固化，调岗不追溯
        owner_user_uuid=current_user.uuid,
        dept_id=current_user.dept_id,
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)
    dept_name = (await db.execute(
        select(Department.name).where(Department.id == order.dept_id)
    )).scalar_one_or_none()
    log.info(f"订单已创建：id={order.id} owner={current_user.uuid} dept={current_user.dept_id}")
    return _order_item(order, current_user.name, dept_name)


@router.put(
    "/{order_id}",
    summary="更新订单",
    description="更新业务字段（标题/金额/状态/备注）；归属字段不可变，且仅范围内可见订单可更新",
    response_model=OrderItem,
)
async def update_order(
    body: OrderUpdateRequest,
    order_id: int = Path(ge=1),
    scope: DataScopeContext = Depends(require_data_permission(ORDER_PATH, "update")),
    db: AsyncSession = Depends(database.get_db),
) -> OrderItem:
    row = await _fetch_order_with_names(db, order_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")
    order = row[0]
    if body.title is not None:
        order.title = body.title
    if body.amount is not None:
        order.amount = body.amount
    if body.status is not None:
        order.status = body.status
    if body.remark is not None:
        order.remark = body.remark
    await db.commit()
    await db.refresh(order)
    return _order_item(order, None, None)


@router.delete(
    "/{order_id}",
    summary="删除订单",
    description="删除范围内可见的订单",
    response_model=SuccessResponse,
)
async def delete_order(
    order_id: int = Path(ge=1),
    scope: DataScopeContext = Depends(require_data_permission(ORDER_PATH, "delete")),
    db: AsyncSession = Depends(database.get_db),
) -> SuccessResponse:
    row = await _fetch_order_with_names(db, order_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")
    order = row[0]
    await db.delete(order)
    await db.commit()
    log.info(f"订单已删除：id={order_id}")
    return SuccessResponse(detail="订单已删除")
