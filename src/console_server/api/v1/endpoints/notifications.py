"""系统通知接口。

两类通知共存：
- 即时旁路通知：self-test / 用户状态提醒（无持久化，尽力而为）。
- 持久化发布通知（公告）：管理员创建，publish_at 到期由调度任务
  （services/notice.py）全员广播；notices 表是唯一持久化来源，
  前端通知详情页据此展示完整内容。

权限模型：
- 创建 / 撤销：需要 api:notifications:create / delete（全局管理员 api:* 覆盖）。
- 列表 / 详情：登录即可；普通用户仅可见已发布（published）通知。
"""

import math
from datetime import datetime, timezone
from typing import cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from console_server.core.constants import (
    NOTIFICATION_PATH,
    NOTIFICATION_DELETE_API,
    NOTIFICATION_POST_API,
    NOTIFICATION_READ_API,
)
from console_server.core.config import settings
from console_server.core.permissions import has_permission
from console_server.db import database
from console_server.model.notice import (
    NOTICE_STATUS_PENDING,
    NOTICE_STATUS_PUBLISHED,
    Notice,
)
from console_server.model.rbac import Permission, Role, User
from console_server.schema.common import SuccessResponse
from console_server.schema.notifications import NotificationPayload
from console_server.schema.notices import (
    NoticeCreateRequest,
    NoticeDetailResponse,
    NoticeItem,
    NoticeListResponse,
    NoticeStatus,
)
from console_server.utils.auth import (
    ADMIN_API,
    get_current_user,
    permission_names,
    require_permission,
)
from console_server.ws.manager import push_to_user

NOTICE_PATH = NOTIFICATION_PATH

router = APIRouter(prefix=f"/{NOTICE_PATH}", tags=[NOTICE_PATH])

log = logger.bind(log_source="notifications")


@router.post(
    "/self-test",
    summary="发送测试系统通知",
    description="向当前登录用户推送一条测试通知，用于验证 WebSocket 推送链路",
    response_model=SuccessResponse,
)
async def send_self_test_notification(
    current_user: User = Depends(get_current_user),
) -> SuccessResponse:
    payload = NotificationPayload(
        id=str(uuid4()),
        title="测试通知",
        content=f"{current_user.name}，这是一条实时推送的系统通知（{datetime.now(timezone.utc).strftime('%H:%M:%S')} UTC）",
        level="info",
        created_at=datetime.now(timezone.utc),
    )
    await push_to_user(str(current_user.uuid), "notice", payload.model_dump(mode="json"))
    return SuccessResponse(detail="通知已通过 WebSocket 推送")


# ---------------------------------------------------------------------------
# 持久化发布通知（公告）
# ---------------------------------------------------------------------------


def _can_view_all_notices(current_user: User) -> bool:
    """是否可查看全部通知（含未发布）：拥有通知读取能力的用户。"""
    return has_permission(permission_names(current_user), NOTIFICATION_READ_API)


async def _fetch_notice_with_creator(
    db: AsyncSession, notice_id: UUID
) -> tuple[Notice, str | None] | None:
    """查询通知及发布人姓名；不存在返回 None。"""
    result = await db.execute(
        select(Notice, User.name).outerjoin(User, Notice.created_by_uuid == User.uuid).where(Notice.id == notice_id)
    )
    return result.first()


def _notice_item(notice: Notice, creator_name: str | None) -> NoticeItem:
    return NoticeItem(
        id=notice.id,
        title=cast(str, notice.title),
        level=cast(str, notice.level),
        status=cast(str, notice.status),
        publish_at=notice.publish_at,
        published_at=notice.published_at,
        created_at=notice.created_at,
        creator_name=creator_name,
    )


def _notice_detail(notice: Notice, creator_name: str | None) -> NoticeDetailResponse:
    return NoticeDetailResponse(
        **_notice_item(notice, creator_name).model_dump(),
        content=cast(str, notice.content),
        updated_at=notice.updated_at,
    )


@router.post(
    "",
    summary="创建发布通知",
    description="管理员创建一条发布通知，到达发布时间后全员广播（需要 api:notifications:create）",
    response_model=NoticeDetailResponse,
)
async def create_notice(
    request: NoticeCreateRequest,
    current_user: User = Depends(require_permission(NOTIFICATION_PATH, NOTIFICATION_POST_API)),
    db: AsyncSession = Depends(database.get_db),
) -> NoticeDetailResponse:
    if request.publish_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="发布时间必须晚于当前时间",
        )
    notice = Notice(
        id=uuid4(),
        title=request.title,
        content=request.content,
        level=request.level,
        publish_at=request.publish_at,
        created_by_uuid=current_user.uuid,
    )
    db.add(notice)
    await db.commit()
    await db.refresh(notice)
    return _notice_detail(notice, current_user.name)


@router.get(
    "",
    summary="获取通知列表",
    description="分页获取通知列表；普通用户仅返回已发布通知，拥有通知读取能力的用户可见全部（含待发布）",
    response_model=NoticeListResponse,
)
async def list_notices(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db),
    page: int = Query(1, ge=1, description="页码，从1开始"),
    page_size: int = Query(
        settings.DEFAULT_PAGE_SIZE,
        ge=1,
        le=settings.MAX_PAGE_SIZE,
        description="每页数量",
    ),
    status_filter: NoticeStatus | None = Query(
        None, alias="status", description="按状态过滤（仅对可见全部通知的用户生效）"
    ),
) -> NoticeListResponse:
    can_view_all = _can_view_all_notices(current_user)
    conditions = []
    if not can_view_all:
        # 普通用户只看到已发布通知，不感知待发布内容
        conditions.append(Notice.status == NOTICE_STATUS_PUBLISHED)
    elif status_filter:
        conditions.append(Notice.status == status_filter)

    total = (
        await db.execute(select(func.count()).select_from(Notice).where(*conditions))
    ).scalar_one()
    total = total or 0

    result = await db.execute(
        select(Notice, User.name)
        .outerjoin(User, Notice.created_by_uuid == User.uuid)
        .where(*conditions)
        .order_by(Notice.publish_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [_notice_item(notice, creator_name) for notice, creator_name in result.all()]
    return NoticeListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total else 0,
    )


@router.get(
    "/{notice_id}",
    summary="获取通知详情",
    description="获取通知完整内容；未发布通知仅对拥有通知读取能力的用户可见",
    response_model=NoticeDetailResponse,
)
async def read_notice(
    notice_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db),
) -> NoticeDetailResponse:
    row = await _fetch_notice_with_creator(db, notice_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知不存在")
    notice, creator_name = row
    if notice.status != NOTICE_STATUS_PUBLISHED and not _can_view_all_notices(current_user):
        # 对普通用户隐藏未发布通知的存在，与列表行为一致
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知不存在")
    return _notice_detail(notice, creator_name)


@router.delete(
    "/{notice_id}",
    summary="撤销未发布通知",
    description="删除一条尚未广播的待发布通知；已发布的通知保留记录不可撤销（需要 api:notifications:delete）",
    response_model=SuccessResponse,
)
async def delete_notice(
    notice_id: UUID,
    current_user: User = Depends(require_permission(NOTIFICATION_PATH, NOTIFICATION_DELETE_API)),
    db: AsyncSession = Depends(database.get_db),
) -> SuccessResponse:
    notice = (
        await db.execute(select(Notice).where(Notice.id == notice_id))
    ).scalar_one_or_none()
    if notice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知不存在")
    if notice.status != NOTICE_STATUS_PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="已发布的通知不能撤销",
        )
    await db.delete(notice)
    await db.commit()
    log.info(f"通知已撤销：id={notice_id} actor={current_user.uuid}")
    return SuccessResponse(detail="未发布通知已撤销")


# ---------------------------------------------------------------------------
# 即时旁路通知：用户状态提醒（无持久化）
# ---------------------------------------------------------------------------


async def notify_user_status_to_admins(
    db: AsyncSession, *, actor_name: str, target_name: str, is_active: bool
) -> None:
    """用户停用/启用后通知拥有全局管理权限（api:*）的激活管理员。

    - 只推送给在线管理员：离线投递无消费方，安全跳过（无持久化补偿）。
    - 任何异常只记录日志，不影响已提交完成的业务操作。
    """
    try:
        result = await db.execute(
            select(User.uuid)
            .join(User.roles)
            .join(Role.permissions)
            .where(Permission.name == ADMIN_API, User.is_active.is_(True))
        )
        admin_uuids = result.scalars().all()
    except Exception as e:
        log.warning(f"查询管理员列表失败，跳过用户状态通知：{e}")
        return
    if not admin_uuids:
        return

    action = "停用" if not is_active else "启用"
    payload = NotificationPayload(
        id=str(uuid4()),
        title=f"用户已{action}",
        content=f"{actor_name} 已{action}用户「{target_name}」",
        level="warning" if not is_active else "success",
        created_at=datetime.now(timezone.utc),
    )
    for admin_uuid in admin_uuids:
        await push_to_user(str(admin_uuid), "notice", payload.model_dump(mode="json"))


async def notify_user_deactivated_to_self(target: User, *, actor_name: str) -> None:
    """停用后通知被停用的用户本人，并通过 force_logout 事件让前端强制登出。

    - 走独立事件而非 "notice"：前端需要按事件语义执行登出流程，而不只是弹窗。
    - 用户此刻仍在线（连接尚未被服务端断开），推送尽力而为；
      push_to_user 内部吞异常，不会影响已提交完成的业务操作。
    """
    payload = NotificationPayload(
        id=str(uuid4()),
        title="账号已停用",
        content=f"您的账号已被 {actor_name} 停用，如有疑问请联系管理员",
        level="error",
        created_at=datetime.now(timezone.utc),
    )
    await push_to_user(str(target.uuid), "force_logout", payload.model_dump(mode="json"))
