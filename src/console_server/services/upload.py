"""断点续传 + 秒传核心逻辑（数据权限隔离版）。

存储布局（UPLOAD_DIR 下）::

    storage/
    ├── chunks/<fileHash>/<ownerKey>/  # 每会话（内容+归属者）独立分片目录
    │     <index> 已校验分片、<index>.tmp 写入中、<hash>.merging 合并中
    └── files/<fileName>               # 合并后的最终文件（同名不同内容加 hash 后缀消歧）

归属与可见性（数据权限，设计方案 §7 阶段三）：
- upload_sessions 按用户隔离：PK (file_hash, owner)，同一内容不同用户
  各自维护续传状态，互不可见；
- upload_files（秒传索引）继承 DataScopedMixin：命中与下载按数据范围
  裁剪，"知道哈希"不再等于"拿到文件"；不同范围用户上传同一内容各自
  落一行索引，磁盘文件按内容 MD5 消歧复用。

状态源是 PostgreSQL 三张表（upload_sessions / upload_chunks / upload_files），
磁盘只存分片与最终文件；秒传索引独立于会话生命周期，清理会话不影响秒传。
"""

import hashlib
import math
import os
import re
import shutil
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path

from anyio import to_thread
from loguru import logger
from sqlalchemy import delete as sa_delete
from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from console_server.core.config import settings
from console_server.model.rbac import User
from console_server.model.upload import UploadChunk, UploadFile, UploadSession

log = logger.bind(log_source="upload")

HASH_LENGTH = 32
_NAME_UNSAFE = re.compile(r"[\\/]|\.\.")
_COPY_BUFFER = 1024 * 1024


class UploadError(Exception):
    """带 HTTP 状态码的上传业务异常，端点层转换为 HTTPException。"""

    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


# ---------------------------------------------------------------------------
# 目录与文件名
# ---------------------------------------------------------------------------


def upload_root() -> Path:
    return Path(settings.UPLOAD_DIR)


def owner_key(owner_uuid) -> str:
    """分片目录名用的归属者短标识（uuid 去横线前 12 位）。"""
    return str(owner_uuid).replace("-", "")[:12]


def chunks_dir(file_hash: str, owner_uuid) -> Path:
    return upload_root() / "chunks" / file_hash / owner_key(owner_uuid)


def files_dir() -> Path:
    return upload_root() / "files"


def ensure_upload_dirs() -> None:
    files_dir().mkdir(parents=True, exist_ok=True)
    (upload_root() / "chunks").mkdir(parents=True, exist_ok=True)


def sanitize_file_name(name: str) -> str:
    """过滤路径穿越字符；合法则原样返回。"""
    cleaned = name.strip()
    if not cleaned or cleaned in {".", ".."} or _NAME_UNSAFE.search(cleaned):
        raise UploadError(400, "fileName 含有非法字符")
    return cleaned[:512]


# ---------------------------------------------------------------------------
# 哈希工具
# ---------------------------------------------------------------------------


def md5_of_path(path: Path, buffer_size: int = _COPY_BUFFER) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(buffer_size):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# 秒传索引（per-owner 行，纳入数据权限全局过滤）
# ---------------------------------------------------------------------------


async def _drop_stale_index(db: AsyncSession, record: UploadFile) -> None:
    """摘除脏索引记录。按 PK (hash, owner) 比对 path，避免误删并发写入的新条目。"""
    await db.execute(
        sa_delete(UploadFile).where(
            UploadFile.file_hash == record.file_hash,
            UploadFile.owner_user_uuid == record.owner_user_uuid,
            UploadFile.path == record.path,
        )
    )
    await db.commit()
    log.warning(f"已摘除失效秒传索引：{record.file_hash} -> {record.path}")


async def lookup_instant(
    db: AsyncSession, file_hash: str, expected_size: int, caller_uuid
) -> UploadFile | None:
    """秒传命中判定：范围内索引有 + 文件存在 + 大小一致，三者缺一不可。

    行可见性由全局数据范围过滤自动注入（UploadFile 继承 Mixin）：
    跨范围用户看不到他人的索引行，秒传不命中。同内容可能存在多个
    可见归属者的行，优先取调用者自己的，其次最早登记的。
    """
    result = await db.execute(
        select(UploadFile)
        .where(UploadFile.file_hash == file_hash)
        .order_by(UploadFile.owner_user_uuid != caller_uuid, UploadFile.merged_at)
        .limit(1)
    )
    record = result.scalar_one_or_none()
    if record is None:
        return None
    path = upload_root() / record.path
    if not path.is_file():
        await _drop_stale_index(db, record)
        return None
    actual_size = path.stat().st_size
    if actual_size == record.size == expected_size:
        return record
    actual_hash = await to_thread.run_sync(md5_of_path, path)
    if actual_hash == file_hash:
        record.size = actual_size
        await db.commit()
        return record if actual_size == expected_size else None
    await _drop_stale_index(db, record)
    return None


async def register_instant(
    db: AsyncSession, *, file_hash: str, owner: User,
    path: str, file_name: str, size: int,
) -> None:
    """写入/更新当前用户的秒传索引行（upsert，按 hash + owner）。

    dept_id 为归属部门快照；用户未归属部门时为 NULL（仅 SELF/ALL 档可见）。
    """
    stmt = pg_insert(UploadFile).values(
        file_hash=file_hash,
        owner_user_uuid=owner.uuid,
        dept_id=owner.dept_id,
        path=path, file_name=file_name, size=size,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[UploadFile.file_hash, UploadFile.owner_user_uuid],
        set_={"dept_id": owner.dept_id, "path": path,
              "file_name": file_name, "size": size},
    )
    await db.execute(stmt)


# ---------------------------------------------------------------------------
# 分片查询
# ---------------------------------------------------------------------------


async def get_uploaded_indexes(db: AsyncSession, owner: User, file_hash: str) -> list[int]:
    result = await db.execute(
        select(UploadChunk.chunk_index)
        .where(UploadChunk.file_hash == file_hash,
               UploadChunk.owner_user_uuid == owner.uuid)
        .order_by(UploadChunk.chunk_index)
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# init / check
# ---------------------------------------------------------------------------


def _validate_hash(value: str, field: str) -> str:
    value = value.strip().lower()
    if len(value) != HASH_LENGTH or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise UploadError(400, f"{field} 不是合法的 32 位 MD5")
    return value


async def init_upload(
    db: AsyncSession, *, owner: User, file_hash: str, file_name: str, file_size: int,
    chunk_size: int, chunk_count: int, total_hash: str,
) -> dict:
    file_name = sanitize_file_name(file_name)
    file_hash = _validate_hash(file_hash, "fileHash")
    total_hash = _validate_hash(total_hash, "totalHash")
    if file_hash != total_hash:
        raise UploadError(400, "fileHash 与 totalHash 不一致")
    if file_size > settings.UPLOAD_MAX_FILE_SIZE:
        raise UploadError(413, f"文件超过大小上限（{settings.UPLOAD_MAX_FILE_SIZE} 字节）")
    if chunk_count != math.ceil(file_size / chunk_size):
        raise UploadError(400, "chunkCount 与 fileSize/chunkSize 不匹配")

    # 秒传：范围内可见的索引行命中即成功，不建会话
    hit = await lookup_instant(db, file_hash, file_size, caller_uuid=owner.uuid)
    if hit is not None:
        return {
            "hit": True,
            "file_path": hit.path,
            "file_name": hit.file_name,
            "uploaded": [],
        }

    ensure_upload_dirs()
    # 会话按用户隔离：同一内容不同用户各有自己的会话
    session = await db.get(UploadSession, (file_hash, owner.uuid))
    if session is not None:
        if session.merged:
            # 已合并但本人秒传索引缺失的兜底：能重建就按秒传返回，否则走下方重置
            merged_path = session.merged_path or ""
            path = upload_root() / merged_path
            if merged_path and path.is_file() and path.stat().st_size == session.file_size:
                await register_instant(
                    db, file_hash=file_hash, owner=owner,
                    path=merged_path, file_name=session.file_name,
                    size=session.file_size,
                )
                await db.commit()
                return {
                    "hit": True, "file_path": merged_path,
                    "file_name": session.file_name, "uploaded": [],
                }
        if (
            session.merged
            or session.file_name != file_name
            or session.file_size != file_size
            or session.chunk_size != chunk_size
            or session.chunk_count != chunk_count
        ):
            # 已合并但文件丢失，或同一内容换了切法/文件名：
            # 重置会话并丢弃旧分片（分片边界已变化，旧记录与旧分片文件均无效）
            await db.execute(sa_delete(UploadChunk).where(
                UploadChunk.file_hash == file_hash,
                UploadChunk.owner_user_uuid == owner.uuid,
            ))
            session.merged = False
            session.merged_path = None
            session.last_error = None
            session.file_name = file_name
            session.file_size = file_size
            session.chunk_size = chunk_size
            session.chunk_count = chunk_count
            await db.commit()
            await to_thread.run_sync(
                partial(shutil.rmtree, chunks_dir(file_hash, owner.uuid),
                        ignore_errors=True)
            )
            log.info(f"重置上传会话（文件丢失或切片参数变化）：{file_hash}")
        uploaded = await get_uploaded_indexes(db, owner, file_hash)
        return {"hit": False, "uploaded": uploaded}

    db.add(
        UploadSession(
            file_hash=file_hash,
            owner_user_uuid=owner.uuid,
            dept_id=owner.dept_id,
            file_name=file_name, file_size=file_size,
            chunk_size=chunk_size, chunk_count=chunk_count, total_hash=total_hash,
        )
    )
    await db.commit()
    return {"hit": False, "uploaded": []}


async def check_uploaded(db: AsyncSession, owner: User, file_hash: str) -> list[int]:
    file_hash = _validate_hash(file_hash, "fileHash")
    return await get_uploaded_indexes(db, owner, file_hash)


# ---------------------------------------------------------------------------
# 分片写入
# ---------------------------------------------------------------------------


def _save_chunk_sync(directory: Path, index: int, chunk_hash: str, data: bytes) -> None:
    """原子写分片：写 <index>.tmp → MD5 校验 → os.replace 为 <index>。"""
    directory.mkdir(parents=True, exist_ok=True)
    tmp_path = directory / f"{index}.tmp"
    final_path = directory / str(index)
    try:
        tmp_path.write_bytes(data)
        if hashlib.md5(data).hexdigest() != chunk_hash:
            raise UploadError(422, "分片哈希校验失败")
        os.replace(tmp_path, final_path)
    finally:
        tmp_path.unlink(missing_ok=True)


async def receive_chunk(
    db: AsyncSession, *, owner: User, file_hash: str, index: int,
    chunk_hash: str, data: bytes,
) -> int:
    """落盘单个分片并登记，返回该会话已收分片总数。"""
    file_hash = _validate_hash(file_hash, "fileHash")
    chunk_hash = _validate_hash(chunk_hash, "chunkHash")
    session = await db.get(UploadSession, (file_hash, owner.uuid))
    if session is None:
        raise UploadError(404, "上传会话不存在，请先调用 init")
    if session.merged:
        raise UploadError(409, "文件已合并，无需继续上传分片")
    if not 0 <= index < session.chunk_count:
        raise UploadError(400, f"分片下标越界：{index}")
    expected = min(session.chunk_size, session.file_size - index * session.chunk_size)
    if len(data) != expected:
        raise UploadError(
            400, f"分片大小不符：期望 {expected} 字节，实际 {len(data)} 字节"
        )

    directory = chunks_dir(file_hash, owner.uuid)
    await to_thread.run_sync(
        _save_chunk_sync, directory, index, chunk_hash, data
    )
    # upsert（而非 do_nothing）：磁盘分片被清理后重传同一分片可修复脏记录
    stmt = pg_insert(UploadChunk).values(
        file_hash=file_hash, owner_user_uuid=owner.uuid,
        chunk_index=index, chunk_hash=chunk_hash,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[UploadChunk.file_hash, UploadChunk.owner_user_uuid,
                        UploadChunk.chunk_index],
        set_={"chunk_hash": chunk_hash},
    )
    await db.execute(stmt)
    received = await db.scalar(
        select(sa_func.count())
        .select_from(UploadChunk)
        .where(UploadChunk.file_hash == file_hash,
               UploadChunk.owner_user_uuid == owner.uuid)
    )
    await db.commit()
    return int(received or 0)


# ---------------------------------------------------------------------------
# 合并
# ---------------------------------------------------------------------------


def _merge_sync(directory: Path, chunk_count: int, total_hash: str) -> tuple[Path, str]:
    """顺序拼接分片到 <hash>.merging 并校验整体 MD5。返回 (临时路径, 实际哈希)。"""
    merging = directory / f"{directory.name}.merging"
    digest = hashlib.md5()
    try:
        with open(merging, "wb") as out:
            for i in range(chunk_count):
                with open(directory / str(i), "rb") as src:
                    while chunk := src.read(_COPY_BUFFER):
                        digest.update(chunk)
                        out.write(chunk)
    except UploadError:
        raise
    except Exception as exc:
        merging.unlink(missing_ok=True)
        raise UploadError(500, f"合并分片失败：{exc}") from exc
    actual = digest.hexdigest()
    if actual != total_hash:
        merging.unlink(missing_ok=True)
        raise UploadError(422, "整体哈希校验失败（hash mismatch）")
    return merging, actual


def _resolve_target_sync(file_name: str, file_hash: str, merging: Path) -> tuple[Path, bool]:
    """决定合并产物的最终落盘位置。返回 (目标路径, 是否复用已有文件)。

    - files/<fileName> 不存在：直接使用；
    - 存在且 MD5 相同：复用已有文件，丢弃本次合并产物（deduplicated）；
    - 存在但 MD5 不同：<stem>_<hash前8位><ext>，冲突则退到 12/16/32 位。
    """
    target = files_dir() / file_name
    if not target.exists():
        return target, False
    if md5_of_path(target) == file_hash:
        return target, True
    stem, ext = os.path.splitext(file_name)
    for width in (8, 12, 16, 32):
        candidate = files_dir() / f"{stem}_{file_hash[:width]}{ext}"
        if not candidate.exists():
            return candidate, False
    raise UploadError(500, "无法为目标文件分配落盘路径")


def _finalize_merge_sync(merging: Path, target: Path, reused: bool) -> int:
    """reused=True 时丢弃合并产物复用已有文件；否则原子改名落盘。返回最终大小。"""
    if reused:
        merging.unlink(missing_ok=True)
    else:
        os.replace(merging, target)
    return target.stat().st_size


async def merge_upload(db: AsyncSession, owner: User, file_hash: str) -> dict:
    file_hash = _validate_hash(file_hash, "fileHash")
    # 行锁串行化并发 merge（重复 merge 幂等返回）
    result = await db.execute(
        select(UploadSession)
        .where(UploadSession.file_hash == file_hash,
               UploadSession.owner_user_uuid == owner.uuid)
        .with_for_update()
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise UploadError(404, "上传会话不存在，请先调用 init")

    if session.merged:
        # 幂等返回；顺带修复本人缺失的秒传索引行
        record = await db.get(UploadFile, (file_hash, owner.uuid))
        if record is None:
            path = session.merged_path or ""
            if path and (upload_root() / path).is_file():
                await register_instant(
                    db, file_hash=file_hash, owner=owner,
                    path=path, file_name=session.file_name, size=session.file_size,
                )
                await db.commit()
        path = session.merged_path or ""
        return {
            "path": path,
            "size": session.file_size,
            "hash": file_hash,
            "deduplicated": False,
        }

    # DB 层缺失检查
    have = set(await get_uploaded_indexes(db, owner, file_hash))
    missing = sorted(set(range(session.chunk_count)) - have)
    if missing:
        preview = missing[:10]
        raise UploadError(400, f"缺少分片: {preview}{' ...' if len(missing) > 10 else ''}")

    # 磁盘层缺失检查（DB 有记录但文件被清理）
    directory = chunks_dir(file_hash, owner.uuid)
    absent = [i for i in range(session.chunk_count) if not (directory / str(i)).is_file()]
    if absent:
        await db.execute(
            sa_delete(UploadChunk).where(
                UploadChunk.file_hash == file_hash,
                UploadChunk.owner_user_uuid == owner.uuid,
                UploadChunk.chunk_index.in_(absent),
            )
        )
        await db.commit()
        preview = absent[:10]
        raise UploadError(400, f"缺少分片: {preview}{' ...' if len(absent) > 10 else ''}")

    try:
        merging, actual = await to_thread.run_sync(
            _merge_sync, directory, session.chunk_count, session.total_hash
        )
        target, reused = await to_thread.run_sync(
            _resolve_target_sync, session.file_name, file_hash, merging
        )
        size = await to_thread.run_sync(_finalize_merge_sync, merging, target, reused)
    except UploadError as exc:
        if exc.status_code == 422:
            session.merged = False
            session.last_error = "hash mismatch"
            await db.commit()
        raise

    relative = target.relative_to(upload_root()).as_posix()
    await register_instant(
        db, file_hash=file_hash, owner=owner,
        path=relative, file_name=session.file_name, size=size,
    )
    session.merged = True
    session.merged_path = relative
    session.last_error = None
    # 合并成功即清理：分片行与分片目录不再需要（秒传索引在 upload_files 表中，不受影响）
    await db.execute(sa_delete(UploadChunk).where(
        UploadChunk.file_hash == file_hash,
        UploadChunk.owner_user_uuid == owner.uuid,
    ))
    await db.commit()
    await to_thread.run_sync(
        partial(shutil.rmtree, directory, ignore_errors=True)
    )
    log.info(f"合并完成：{file_hash} -> {relative}（deduplicated={reused}，分片已清理）")
    return {"path": relative, "size": size, "hash": actual, "deduplicated": reused}


# ---------------------------------------------------------------------------
# 下载
# ---------------------------------------------------------------------------


async def resolve_download(
    db: AsyncSession, owner: User, file_hash: str
) -> tuple[Path, str]:
    """返回 (文件绝对路径, 下载文件名)。

    优先查范围内可见的秒传索引（全局过滤自动注入）；其次回落到
    本人已合并的会话（显式 owner 条件——会话表不纳入过滤，必须限本人，
    防止通过他人会话绕过范围裁剪）。
    """
    file_hash = _validate_hash(file_hash, "fileHash")
    result = await db.execute(
        select(UploadFile)
        .where(UploadFile.file_hash == file_hash)
        .order_by(UploadFile.owner_user_uuid != owner.uuid, UploadFile.merged_at)
        .limit(1)
    )
    record = result.scalar_one_or_none()
    if record is not None:
        path = upload_root() / record.path
        if path.is_file():
            return path, record.file_name
        await _drop_stale_index(db, record)
    session = await db.execute(
        select(UploadSession)
        .where(UploadSession.file_hash == file_hash,
               UploadSession.owner_user_uuid == owner.uuid,
               UploadSession.merged.is_(True),
               UploadSession.merged_path.is_not(None))
        .limit(1)
    )
    merged = session.scalar_one_or_none()
    if merged is not None:
        path = upload_root() / merged.merged_path
        if path.is_file():
            return path, merged.file_name
    raise UploadError(404, "文件不存在或尚未上传完成")


# ---------------------------------------------------------------------------
# 过期清理
# ---------------------------------------------------------------------------


async def cleanup_expired_sessions(db: AsyncSession) -> int:
    """清理过期上传会话的分片目录。

    - 未合并且超过过期时间的会话：删 DB 行（分片行级联）+ 删分片目录；
    - 已合并会话：分片目录与分片行不再需要，一并删除（秒传索引不受影响）。

    本函数查询的会话/分片表不纳入数据权限过滤（协议状态），无请求
    上下文的后台调度可直接调用。返回本次删除的过期会话数。
    """
    now = datetime.now(timezone.utc)
    expire_before = now - timedelta(hours=settings.UPLOAD_SESSION_EXPIRE_HOURS)
    stale_dirs: list[Path] = []
    removed = 0

    expired = await db.execute(
        select(UploadSession.file_hash, UploadSession.owner_user_uuid).where(
            UploadSession.merged.is_(False),
            UploadSession.created_at < expire_before,
        )
    )
    for file_hash, owner_uuid in expired.all():
        await db.execute(sa_delete(UploadChunk).where(
            UploadChunk.file_hash == file_hash,
            UploadChunk.owner_user_uuid == owner_uuid,
        ))
        await db.execute(sa_delete(UploadSession).where(
            UploadSession.file_hash == file_hash,
            UploadSession.owner_user_uuid == owner_uuid,
        ))
        stale_dirs.append(chunks_dir(file_hash, owner_uuid))
        removed += 1

    merged = await db.execute(
        select(UploadSession.file_hash, UploadSession.owner_user_uuid).where(
            UploadSession.merged.is_(True)
        )
    )
    for file_hash, owner_uuid in merged.all():
        await db.execute(sa_delete(UploadChunk).where(
            UploadChunk.file_hash == file_hash,
            UploadChunk.owner_user_uuid == owner_uuid,
        ))
        stale_dirs.append(chunks_dir(file_hash, owner_uuid))

    await db.commit()

    for directory in stale_dirs:
        if directory.exists():
            await to_thread.run_sync(
                partial(shutil.rmtree, directory, ignore_errors=True)
            )
    if stale_dirs:
        log.info(f"上传清理：移除 {len(stale_dirs)} 个分片目录，删除过期会话 {removed} 个")
    return removed
