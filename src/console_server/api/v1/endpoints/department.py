"""部门管理接口：物化路径树 CRUD + 移动时后代 path 批量维护。

数据权限组织维度（docs/数据权限设计方案.md §3.1）。
"""

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import APIRouter, Depends, HTTPException, Path, status

from console_server.core.constants import (
    DEPARTMENT_PATH,
    DEPARTMENT_GET_API,
    DEPARTMENT_POST_API,
    DEPARTMENT_PUT_API,
    DEPARTMENT_DELETE_API,
)
from console_server.db import database
from console_server.model.department import Department, department_path
from console_server.model.rbac import AuthorizationAudit, User
from console_server.schema.common import SuccessResponse
from console_server.schema.department import (
    DepartmentCreate,
    DepartmentResponse,
    DepartmentTreeNode,
    DepartmentUpdateRequest,
)
from console_server.utils.auth import require_permission

router = APIRouter(prefix=f"/{DEPARTMENT_PATH}", tags=[DEPARTMENT_PATH])


def _node_response(dept: Department, user_count: int) -> DepartmentResponse:
    return DepartmentResponse(
        id=dept.id, name=dept.name, parent_id=dept.parent_id, path=dept.path,
        is_active=dept.is_active, is_editable=dept.is_editable,
        is_deletable=dept.is_deletable, user_count=user_count,
        created_at=dept.created_at, updated_at=dept.updated_at,
    )


async def _user_counts_by_dept(db: AsyncSession) -> dict[int, int]:
    """直接归属用户数；用于前端删除保护提示。"""
    result = await db.execute(
        select(User.dept_id, func.count()).where(User.dept_id.isnot(None))
        .group_by(User.dept_id)
    )
    return {dept_id: count for dept_id, count in result.all()}


async def _get_department(db: AsyncSession, dept_id: int) -> Department:
    result = await db.execute(select(Department).where(Department.id == dept_id))
    dept = result.scalar_one_or_none()
    if dept is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department not found")
    return dept


async def _validate_parent(db: AsyncSession, parent_id: int) -> Department:
    parent = await db.execute(select(Department).where(Department.id == parent_id))
    parent_dept = parent.scalar_one_or_none()
    if parent_dept is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Parent department not found")
    return parent_dept


def _build_tree(depts: list[Department], user_counts: dict[int, int]) -> list[DepartmentTreeNode]:
    """内存组树：部门量级小（组织架构），无需递归查询。"""
    nodes = {
        dept.id: DepartmentTreeNode(**_node_response(dept, user_counts.get(dept.id, 0)).model_dump())
        for dept in depts
    }
    roots: list[DepartmentTreeNode] = []
    for dept in depts:
        node = nodes[dept.id]
        parent = nodes.get(dept.parent_id) if dept.parent_id else None
        if parent is None:
            roots.append(node)
        else:
            parent.children.append(node)
    return roots


@router.get(
    "/tree",
    summary="获取部门树",
    description="返回完整部门树（含各节点直接归属用户数），前端 antd Tree 渲染",
    response_model=list[DepartmentTreeNode],
)
async def get_department_tree(
    current_user: User = Depends(require_permission(DEPARTMENT_PATH, DEPARTMENT_GET_API)),
    db: AsyncSession = Depends(database.get_db),
) -> list[DepartmentTreeNode]:
    """部门数据不是 DataScoped 业务数据，按功能权限整树可见。"""
    result = await db.execute(select(Department).order_by(Department.id))
    depts = list(result.scalars().all())
    return _build_tree(depts, await _user_counts_by_dept(db))


@router.post(
    "/create",
    summary="创建部门",
    description="创建部门节点；parent_id 为空表示根部门，path 在 flush 后回填",
    response_model=SuccessResponse,
)
async def create_department(
    body: DepartmentCreate,
    current_user: User = Depends(require_permission(DEPARTMENT_PATH, DEPARTMENT_POST_API)),
    db: AsyncSession = Depends(database.get_db),
) -> SuccessResponse:
    parent_path = "/"
    if body.parent_id is not None:
        parent_path = (await _validate_parent(db, body.parent_id)).path
    dept = Department(
        name=body.name, parent_id=body.parent_id, is_active=body.is_active,
        is_editable=True, is_deletable=True, path=parent_path,  # path 先占位，flush 后回填
    )
    db.add(dept)
    await db.flush()  # 取得自增 id
    dept.path = department_path(parent_path, dept.id)
    db.add(AuthorizationAudit(
        actor_id=current_user.id, target_type="department", target_id=dept.id,
        action="create", before={},
        after={"name": dept.name, "parent_id": dept.parent_id, "path": dept.path},
    ))
    await db.commit()
    return SuccessResponse()


@router.put(
    "/{dept_id}/update",
    summary="更新部门",
    description="更新名称/启用状态；parent_id 变更为移动子树，自动批量维护后代 path",
    response_model=SuccessResponse,
)
async def update_department(
    body: DepartmentUpdateRequest,
    dept_id: int = Path(ge=1, description="部门 ID"),
    current_user: User = Depends(require_permission(DEPARTMENT_PATH, DEPARTMENT_PUT_API)),
    db: AsyncSession = Depends(database.get_db),
) -> SuccessResponse:
    dept = await _get_department(db, dept_id)
    if not dept.is_editable:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department cannot be edited")

    old_parent_id, old_path = dept.parent_id, dept.path
    moving = body.parent_id != old_parent_id
    if moving:
        if body.parent_id is not None:
            parent = await _validate_parent(db, body.parent_id)
            # 禁止移动到自身或自身后代（物化路径前缀判断）
            if parent.id == dept.id or parent.path.startswith(dept.path):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot move a department under itself or its descendants",
                )
            new_path = department_path(parent.path, dept.id)
        else:
            new_path = department_path("/", dept.id)
        if new_path != old_path:
            # 批量重写子树路径：后代新路径 = 新节点路径 + 原相对路径
            await db.execute(
                update(Department)
                .where(Department.path.like(f"{old_path}%"))
                .values(path=func.concat(new_path, func.substr(Department.path, len(old_path) + 1)))
            )
        dept.path = new_path

    before = {"name": dept.name, "parent_id": dept.parent_id, "is_active": dept.is_active}
    dept.name = body.name
    dept.parent_id = body.parent_id
    dept.is_active = body.is_active
    db.add(AuthorizationAudit(
        actor_id=current_user.id, target_type="department", target_id=dept.id,
        action="update" if not moving else "move",
        before=before,
        after={"name": dept.name, "parent_id": dept.parent_id, "is_active": dept.is_active,
               "path": dept.path},
    ))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Department changed concurrently, please retry") from exc
    return SuccessResponse()


@router.delete(
    "/{dept_id}/remove",
    summary="删除部门",
    description="仅允许删除无子部门且无直接归属用户的部门",
    response_model=SuccessResponse,
)
async def remove_department(
    dept_id: int = Path(ge=1, description="部门 ID"),
    current_user: User = Depends(require_permission(DEPARTMENT_PATH, DEPARTMENT_DELETE_API)),
    db: AsyncSession = Depends(database.get_db),
) -> SuccessResponse:
    dept = await _get_department(db, dept_id)
    if not dept.is_deletable:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department cannot be deleted")
    # 子部门存在性用物化路径判断（含自身，排除自身后须为空）
    result = await db.execute(
        select(func.count()).select_from(Department)
        .where(Department.path.like(f"{dept.path}%"), Department.id != dept.id)
    )
    if result.scalar_one():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "department_has_children", "message": "该部门存在子部门，请先删除或移动子部门",
        })
    result = await db.execute(
        select(func.count()).select_from(User).where(User.dept_id == dept_id)
    )
    user_count = result.scalar_one()
    if user_count:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "department_has_users",
            "message": f"该部门仍有 {user_count} 个用户，请先调整用户归属",
            "user_count": user_count,
        })
    db.add(AuthorizationAudit(
        actor_id=current_user.id, target_type="department", target_id=dept.id,
        action="delete",
        before={"name": dept.name, "parent_id": dept.parent_id, "path": dept.path}, after={},
    ))
    try:
        await db.execute(delete(Department).where(Department.id == dept_id))
        await db.commit()
    except IntegrityError:
        # 未来业务表 FK RESTRICT 引用该部门时，删除被数据库拒绝
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "department_in_use", "message": "该部门已被业务数据引用，无法删除",
        })
    return SuccessResponse()
