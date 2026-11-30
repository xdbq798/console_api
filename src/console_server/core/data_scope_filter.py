"""SQLAlchemy 全局数据范围过滤（with_loader_criteria 兜底）与显式豁免。

规则（fail-closed）：
- 所有针对 DataScopedMixin 模型的 ORM 实体查询强制附加范围条件；
- 会话无 data_scope_ctx 时条件为恒假（返回空集），不抛错、不泄露；
- 豁免必须通过 exempt_data_scope / data_scope_exemption 显式声明，
  只影响当前会话（进入生效、退出还原），并记录审计与日志。

实现说明：criteria 按查询中的具体实体直接构造（不用闭包 lambda），
避免 SQLAlchemy lambda 缓存把不同请求的数据范围"串"在一起。
关系加载（eager/lazy）会自动沿 with_loader_criteria 传播过滤。

安装时机：db.database 模块导入时调用 install_data_scope_filter()，
事件挂在 orm.Session 类上，同步/异步会话均生效。
"""

import logging
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import false
from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria

from console_server.model.data_scope import DataScopedMixin
from .data_scope import DataScopeContext
from .data_scope_resolve import scope_condition

logger = logging.getLogger(__name__)

DATA_SCOPE_CTX_KEY = "data_scope_ctx"
DATA_SCOPE_SKIP_KEY = "data_scope_skip"


def _sync_session(session: Session) -> Session:
    """AsyncSession 包装的底层同步 Session 会直接触发事件；兼容两层取 info。"""
    return getattr(session, "sync_session", session)


def set_data_scope_ctx(db, ctx: DataScopeContext) -> None:
    """把解析好的数据范围上下文写入会话，供全局过滤事件读取。"""
    _sync_session(db).info[DATA_SCOPE_CTX_KEY] = ctx


def exempt_data_scope(db, reason: str) -> None:
    """显式豁免当前会话的数据范围过滤（统计/报表等场景专用）。

    只设标记并记录日志；审计行由调用方在 commit 前通过
    audit_data_scope_exemption 写入（那里才有操作者信息）。
    """
    _sync_session(db).info[DATA_SCOPE_SKIP_KEY] = True
    logger.warning("数据范围豁免已启用（%s）——仅限统计/报表场景", reason)


@contextmanager
def data_scope_exemption(db, reason: str) -> Iterator[None]:
    """临时豁免上下文管理器：进入生效、退出还原。"""
    exempt_data_scope(db, reason)
    try:
        yield
    finally:
        _sync_session(db).info.pop(DATA_SCOPE_SKIP_KEY, None)


def audit_data_scope_exemption(db, actor_id: int | None, reason: str) -> None:
    """豁免查询审计：写 authorization_audits（target_type='data_scope'）。

    由调用方在豁免查询后、commit 前调用，审计行随业务事务一起落库
    （设计方案 §4.4：豁免必须携带 reason 并可审计）。
    """
    from console_server.model.rbac import AuthorizationAudit  # 局部导入避免循环依赖

    _sync_session(db).add(AuthorizationAudit(
        actor_id=actor_id,
        target_type="data_scope",
        target_id=actor_id if actor_id is not None else 0,
        action="exempt_query",
        before={},
        after={"reason": reason},
    ))


def _scoped_entities(statement) -> list:
    """从 select 语句的列描述中收集命中 DataScopedMixin 的实体（按类去重）。

    两类描述都算命中：
    - 实体选择（select(Order)）：desc.type 即实体类；
    - 列选择（select(Order.status, func.count()…)）：desc.entity 指向实体类。
      这一类覆盖聚合统计查询——阶段二验证过纯列选择不会带实体 type 描述，
      不补上它统计聚合就会绕过过滤（阶段三加固）。

    关系加载/eager load 的过滤由 with_loader_criteria 沿加载路径自动传播，
    无需在此处理。
    """
    entities: list = []
    seen: set[int] = set()

    def _collect(cls) -> None:
        if (isinstance(cls, type) and issubclass(cls, DataScopedMixin)
                and id(cls) not in seen):
            seen.add(id(cls))
            entities.append(cls)

    for desc in (getattr(statement, "column_descriptions", None) or []):
        _collect(desc.get("type"))
        _collect(desc.get("entity"))
    return entities


def install_data_scope_filter() -> None:
    """注册 do_orm_execute 事件；本函数只在 database 模块导入时调用一次。"""

    @event.listens_for(Session, "do_orm_execute")
    def _add_scope_criteria(orm_execute_state):
        if (
            not orm_execute_state.is_select
            or orm_execute_state.is_column_load
            or orm_execute_state.is_relationship_load
        ):
            return
        session = orm_execute_state.session
        if session.info.get(DATA_SCOPE_SKIP_KEY):
            return
        entities = _scoped_entities(orm_execute_state.statement)
        if not entities:
            return
        ctx: DataScopeContext | None = session.info.get(DATA_SCOPE_CTX_KEY)
        if ctx is None:
            # fail-closed：无上下文（后台任务、WS 等无请求场景）一律空集
            options = [with_loader_criteria(entity, false(), include_aliases=True)
                       for entity in entities]
        else:
            options = [with_loader_criteria(entity, scope_condition(entity, ctx),
                                            include_aliases=True)
                       for entity in entities]
        orm_execute_state.statement = orm_execute_state.statement.options(*options)
