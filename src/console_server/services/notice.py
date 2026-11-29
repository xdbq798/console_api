"""到期通知的定时发布服务。

由 main.py 的调度任务周期调用：扫描 status=pending 且 publish_at 到期的
通知，全员 WS 广播并置为 published。查询条件本身保证幂等——服务重启、
多 worker 重复扫描都不会重复推送（状态已变更即不再命中）。
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from console_server.model.notice import (
    NOTICE_STATUS_PENDING,
    NOTICE_STATUS_PUBLISHED,
    Notice,
)
from console_server.schema.notifications import NotificationPayload
from console_server.ws.manager import broadcast

# 与 NotificationPayload.content 的上限保持一致，超长正文推送时截断，
# 完整内容通过通知详情页查看。
MAX_PUSH_CONTENT_LENGTH = 500


def build_push_payload(notice: Notice, published_at: datetime) -> dict:
    """构造 WS "notice" 事件载荷；id 与通知主键同源，弹窗按钮据此跳详情页。"""
    payload = NotificationPayload(
        id=str(notice.id),
        title=notice.title,
        content=notice.content[:MAX_PUSH_CONTENT_LENGTH],
        level=notice.level,
        created_at=published_at,
    )
    return payload.model_dump(mode="json")


async def publish_due_notices(
    db: AsyncSession, *, now: datetime | None = None
) -> list[Notice]:
    """发布全部到期通知：先落库再广播。

    - 先更新状态并提交：广播失败（离线无消费方等）不回滚，推送是尽力而为，
      详情页有持久化数据兜底。
    - 广播在提交之后执行：提交失败时不会出现“用户看到弹窗但记录仍是待发布”
      导致的重复推送。
    """
    now = now or datetime.now(timezone.utc)
    result = await db.execute(
        select(Notice)
        .where(Notice.status == NOTICE_STATUS_PENDING, Notice.publish_at <= now)
        .order_by(Notice.publish_at.asc())
    )
    notices = list(result.scalars().all())
    if not notices:
        return []

    for notice in notices:
        notice.status = NOTICE_STATUS_PUBLISHED
        notice.published_at = now
    await db.commit()

    for notice in notices:
        await broadcast("notice", build_push_payload(notice, now))
    return notices
