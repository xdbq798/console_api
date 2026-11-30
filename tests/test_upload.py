"""断点续传 + 秒传服务层回归（数据权限隔离版）。

覆盖：完整上传、秒传、校验失败、消歧、清理，以及阶段三新增的
归属隔离语义——跨范围秒传不可见、下载 404、同内容多归属者各自
索引行、会话按用户隔离、fail-closed、后台清理不受过滤影响。

依赖 PostgreSQL（pg upsert 语法），未配置 CONSOLE_TEST_DATABASE_URL 时跳过，
与 test_auth_tokens.py 的 PostgreSQL 用例约定一致。
"""

import asyncio
import hashlib
import math
import os
import shutil
import tempfile
import unittest
import uuid as uuid_mod
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from console_server.core.config import settings
from console_server.core.data_scope import DataScope, DataScopeContext
from console_server.core.data_scope_filter import (
    DATA_SCOPE_CTX_KEY,
    set_data_scope_ctx,
)
import console_server.db.database  # noqa: F401  导入即安装数据范围全局过滤事件
from console_server.model.common import Base
from console_server.model.department import Department
from console_server.model.rbac import User
from console_server.model.upload import UploadChunk, UploadFile, UploadSession
from console_server.services import upload as upload_service
from console_server.services.upload import UploadError

CHUNK = 64 * 1024


@unittest.skipUnless(
    os.getenv("CONSOLE_TEST_DATABASE_URL"), "未配置独立 PostgreSQL 测试连接"
)
class UploadServiceTests(unittest.IsolatedAsyncioTestCase):
    # asyncpg 连接与事件循环绑定，engine 必须每个用例独立创建（IsolatedAsyncioTestCase 每用例新循环）

    async def asyncSetUp(self):
        self.engine = create_async_engine(
            os.environ["CONSOLE_TEST_DATABASE_URL"], echo=False
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # 只清上传相关表与测试用户，不影响其他用例数据
            for table in ("upload_chunks", "upload_sessions", "upload_files"):
                await conn.exec_driver_sql(f"DELETE FROM {table}")
            await conn.exec_driver_sql(
                "DELETE FROM users WHERE email LIKE '%@upload-test.local'"
            )
            await conn.exec_driver_sql(
                "DELETE FROM departments WHERE name LIKE '上传测试部%'"
            )
        self.storage = tempfile.mkdtemp(prefix="console_upload_test_")
        settings.UPLOAD_DIR = self.storage
        upload_service.ensure_upload_dirs()

        # 部门与用户：dept1(alice/carol) / dept2(bob)
        async with self.session() as db:
            db.add_all([
                Department(id=9901, name="上传测试部1", path="/9901/"),
                Department(id=9902, name="上传测试部2", path="/9902/"),
            ])
            await db.commit()
            self.alice = User(uuid=uuid_mod.uuid4(), name="alice",
                              email="alice@upload-test.local", password="x",
                              is_active=True, dept_id=9901)
            self.carol = User(uuid=uuid_mod.uuid4(), name="carol",
                              email="carol@upload-test.local", password="x",
                              is_active=True, dept_id=9901)
            self.bob = User(uuid=uuid_mod.uuid4(), name="bob",
                            email="bob@upload-test.local", password="x",
                            is_active=True, dept_id=9902)
            self.nodept = User(uuid=uuid_mod.uuid4(), name="nodept",
                               email="nodept@upload-test.local", password="x",
                               is_active=True, dept_id=None)
            db.add_all([self.alice, self.carol, self.bob, self.nodept])
            await db.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()
        shutil.rmtree(self.storage, ignore_errors=True)

    def session(self) -> AsyncSession:
        return AsyncSession(self.engine, expire_on_commit=False)

    def scoped_session(self, user, scope=DataScope.DEPT) -> AsyncSession:
        """带数据范围上下文的会话（模拟端点依赖 require_data_permission）。"""
        db = self.session()
        ctx = DataScopeContext(scope=scope, user_uuid=user.uuid,
                               user_dept_id=user.dept_id,
                               dept_ids=(user.dept_id,) if user.dept_id else ())
        set_data_scope_ctx(db, ctx)
        return db

    def unscoped_session(self) -> AsyncSession:
        """无上下文会话（模拟后台任务，fail-closed）。"""
        db = self.session()
        db.info.pop(DATA_SCOPE_CTX_KEY, None)
        return db

    async def upload_bytes(self, content: bytes, name: str, owner,
                           scope=DataScope.DEPT):
        """走完整 init → chunk × N → merge 流程，返回 (file_hash, result)。"""
        file_hash = hashlib.md5(content).hexdigest()
        chunk_count = math.ceil(len(content) / CHUNK)
        async with self.scoped_session(owner, scope) as db:
            init = await upload_service.init_upload(
                db,
                owner=owner,
                file_hash=file_hash,
                file_name=name,
                file_size=len(content),
                chunk_size=CHUNK,
                chunk_count=chunk_count,
                total_hash=file_hash,
            )
            self.assertFalse(init["hit"])
            for index in range(chunk_count):
                data = content[index * CHUNK : (index + 1) * CHUNK]
                await upload_service.receive_chunk(
                    db,
                    owner=owner,
                    file_hash=file_hash,
                    index=index,
                    chunk_hash=hashlib.md5(data).hexdigest(),
                    data=data,
                )
            result = await upload_service.merge_upload(db, owner, file_hash)
        return file_hash, result

    # ------------------------------------------------------------------
    # 完整上传 + 秒传
    # ------------------------------------------------------------------

    async def test_full_upload_then_instant_hit(self):
        content = os.urandom(CHUNK * 3 + 17)
        file_hash, result = await self.upload_bytes(content, "big.bin", self.alice)
        self.assertFalse(result["deduplicated"])
        self.assertEqual(result["hash"], file_hash)

        # 落盘文件内容一致
        path = upload_service.upload_root() / result["path"]
        self.assertEqual(path.read_bytes(), content)

        # 本人再次 init 同一内容 → 秒传命中，无需任何分片
        async with self.scoped_session(self.alice) as db:
            init = await upload_service.init_upload(
                db,
                owner=self.alice,
                file_hash=file_hash,
                file_name="big.bin",
                file_size=len(content),
                chunk_size=CHUNK,
                chunk_count=math.ceil(len(content) / CHUNK),
                total_hash=file_hash,
            )
        self.assertTrue(init["hit"])
        self.assertEqual(init["file_path"], result["path"])

        # merge 后分片行已清理，check 返回空
        async with self.scoped_session(self.alice) as db:
            uploaded = await upload_service.check_uploaded(db, self.alice, file_hash)
        self.assertEqual(uploaded, [])

    # ------------------------------------------------------------------
    # 数据权限隔离（阶段三核心语义）
    # ------------------------------------------------------------------

    async def test_cross_dept_instant_hidden_and_download_404(self):
        """跨部门：秒传不命中、下载 404（知道哈希 ≠ 拿到文件）。"""
        content = os.urandom(CHUNK)
        file_hash, _ = await self.upload_bytes(content, "secret.bin", self.alice)

        # bob（部门2，DEPT 档）：秒传不可见
        async with self.scoped_session(self.bob) as db:
            init = await upload_service.init_upload(
                db, owner=self.bob, file_hash=file_hash,
                file_name="secret.bin", file_size=len(content),
                chunk_size=CHUNK, chunk_count=1, total_hash=file_hash,
            )
        self.assertFalse(init["hit"])
        # 下载 404
        async with self.scoped_session(self.bob) as db:
            with self.assertRaises(UploadError) as ctx:
                await upload_service.resolve_download(db, self.bob, file_hash)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_same_dept_instant_visible(self):
        """同部门（DEPT 档）：秒传命中、可下载。"""
        content = os.urandom(CHUNK)
        file_hash, result = await self.upload_bytes(content, "team.bin", self.alice)

        async with self.scoped_session(self.carol) as db:
            init = await upload_service.init_upload(
                db, owner=self.carol, file_hash=file_hash,
                file_name="team.bin", file_size=len(content),
                chunk_size=CHUNK, chunk_count=1, total_hash=file_hash,
            )
        self.assertTrue(init["hit"])

        async with self.scoped_session(self.carol) as db:
            path, file_name = await upload_service.resolve_download(
                db, self.carol, file_hash)
        self.assertEqual(file_name, "team.bin")
        self.assertEqual(path.read_bytes(), content)
        self.assertTrue(path.samefile(upload_service.upload_root() / result["path"]))

    async def test_self_scope_hides_same_dept_others(self):
        """SELF 档：同部门他人的文件也按 owner 过滤不可见。"""
        content = os.urandom(CHUNK)
        file_hash, _ = await self.upload_bytes(content, "own.bin", self.alice,
                                               scope=DataScope.SELF)
        # carol（SELF 档）：同部门但 owner 不同 → 不可见
        async with self.scoped_session(self.carol, DataScope.SELF) as db:
            init = await upload_service.init_upload(
                db, owner=self.carol, file_hash=file_hash,
                file_name="own.bin", file_size=len(content),
                chunk_size=CHUNK, chunk_count=1, total_hash=file_hash,
            )
        self.assertFalse(init["hit"])

    async def test_second_owner_dedup_upload_creates_own_row(self):
        """跨部门用户完整上传同一内容：自建会话 + 磁盘去重 + 各自索引行。"""
        content = os.urandom(CHUNK)
        file_hash, result_a = await self.upload_bytes(content, "dup.bin", self.alice)

        # bob 完整上传同一内容：有自己的会话（不再复用 alice 的），merge 复用磁盘文件
        hash_b, result_b = await self.upload_bytes(content, "dup.bin", self.bob)
        self.assertEqual(hash_b, file_hash)
        self.assertTrue(result_b["deduplicated"])
        self.assertEqual(result_a["path"], result_b["path"])

        # 各自索引行都存在，且互相独立可见
        async with self.scoped_session(self.alice) as db:
            row_a = await db.get(UploadFile, (file_hash, self.alice.uuid))
            self.assertIsNotNone(row_a)
        async with self.scoped_session(self.bob) as db:
            row_b = await db.get(UploadFile, (file_hash, self.bob.uuid))
            self.assertIsNotNone(row_b)

    async def test_sessions_isolated_per_owner(self):
        """会话按用户隔离：bob 的断点查询看不到 alice 已传的分片。"""
        content = os.urandom(CHUNK * 2)
        file_hash = hashlib.md5(content).hexdigest()

        async with self.scoped_session(self.alice) as db:
            await upload_service.init_upload(
                db, owner=self.alice, file_hash=file_hash,
                file_name="resume.bin", file_size=len(content),
                chunk_size=CHUNK, chunk_count=2, total_hash=file_hash,
            )
            await upload_service.receive_chunk(
                db, owner=self.alice, file_hash=file_hash, index=0,
                chunk_hash=hashlib.md5(content[:CHUNK]).hexdigest(),
                data=content[:CHUNK],
            )

        # bob init 同一内容：不复用 alice 会话，已传分片为空
        async with self.scoped_session(self.bob) as db:
            init = await upload_service.init_upload(
                db, owner=self.bob, file_hash=file_hash,
                file_name="resume.bin", file_size=len(content),
                chunk_size=CHUNK, chunk_count=2, total_hash=file_hash,
            )
        self.assertFalse(init["hit"])
        self.assertEqual(init["uploaded"], [])

    async def test_fail_closed_without_ctx(self):
        """无数据范围上下文（后台任务）：范围外内容秒传不命中、下载 404。

        本人已合并会话的下载回退是协议语义（仅限 owner 本身），不受过滤；
        fail-closed 防的是跨用户泄露，故用 bob（无自己的会话）验证。
        """
        content = os.urandom(CHUNK)
        file_hash, _ = await self.upload_bytes(content, "fc.bin", self.alice)

        # bob 无上下文：alice 的内容秒传不可见、下载 404
        async with self.unscoped_session() as db:
            init = await upload_service.init_upload(
                db, owner=self.bob, file_hash=file_hash,
                file_name="fc.bin", file_size=len(content),
                chunk_size=CHUNK, chunk_count=1, total_hash=file_hash,
            )
        self.assertFalse(init["hit"])
        async with self.unscoped_session() as db:
            with self.assertRaises(UploadError):
                await upload_service.resolve_download(db, self.bob, file_hash)

        # alice 无上下文：本人文件经会话回退仍可下载（协议语义，非泄露）
        async with self.unscoped_session() as db:
            path, file_name = await upload_service.resolve_download(
                db, self.alice, file_hash)
        self.assertEqual(file_name, "fc.bin")
        self.assertTrue(path.is_file())

    async def test_cleanup_works_without_ctx(self):
        """后台清理任务无上下文：会话/分片表不在过滤范围，清理正常执行。"""
        content = os.urandom(CHUNK)
        file_hash, result = await self.upload_bytes(content, "keep.bin", self.alice)
        self.assertFalse(upload_service.chunks_dir(file_hash, self.alice.uuid).exists())

        # 伪造一个过期未合并会话
        stale_hash = hashlib.md5(b"stale").hexdigest()
        async with self.session() as db:
            db.add(
                UploadSession(
                    file_hash=stale_hash,
                    owner_user_uuid=self.alice.uuid,
                    dept_id=9901,
                    file_name="stale.bin",
                    file_size=CHUNK,
                    chunk_size=CHUNK,
                    chunk_count=1,
                    total_hash=stale_hash,
                    created_at=datetime.now(timezone.utc)
                    - timedelta(hours=settings.UPLOAD_SESSION_EXPIRE_HOURS + 1),
                )
            )
            await db.commit()
        stale_dir = upload_service.chunks_dir(stale_hash, self.alice.uuid)
        stale_dir.mkdir(parents=True, exist_ok=True)

        async with self.unscoped_session() as db:
            removed = await upload_service.cleanup_expired_sessions(db)
        self.assertEqual(removed, 1)
        self.assertFalse(stale_dir.exists())
        # 秒传索引与文件不受清理影响
        async with self.scoped_session(self.alice) as db:
            record = await db.get(UploadFile, (file_hash, self.alice.uuid))
        self.assertIsNotNone(record)
        self.assertTrue((upload_service.upload_root() / record.path).exists())

    # ------------------------------------------------------------------
    # 校验失败
    # ------------------------------------------------------------------

    async def test_chunk_hash_mismatch_rejected(self):
        content = b"0123456789"  # 10 字节，与声明的 file_size 一致
        file_hash = hashlib.md5(content).hexdigest()
        async with self.scoped_session(self.alice) as db:
            await upload_service.init_upload(
                db,
                owner=self.alice,
                file_hash=file_hash,
                file_name="a.bin",
                file_size=len(content),
                chunk_size=CHUNK,
                chunk_count=1,
                total_hash=file_hash,
            )
            with self.assertRaises(UploadError) as ctx:
                await upload_service.receive_chunk(
                    db,
                    owner=self.alice,
                    file_hash=file_hash,
                    index=0,
                    # 大小一致但内容哈希对不上
                    chunk_hash=hashlib.md5(b"tampered-data").hexdigest(),
                    data=content,
                )
        self.assertEqual(ctx.exception.status_code, 422)
        # 失败分片不落盘
        self.assertFalse(
            (upload_service.chunks_dir(file_hash, self.alice.uuid) / "0").exists())

    async def test_merge_with_missing_chunk_rejected(self):
        content = os.urandom(CHUNK * 2)
        file_hash = hashlib.md5(content).hexdigest()
        async with self.scoped_session(self.alice) as db:
            await upload_service.init_upload(
                db,
                owner=self.alice,
                file_hash=file_hash,
                file_name="partial.bin",
                file_size=len(content),
                chunk_size=CHUNK,
                chunk_count=2,
                total_hash=file_hash,
            )
            data = content[:CHUNK]
            await upload_service.receive_chunk(
                db,
                owner=self.alice,
                file_hash=file_hash,
                index=0,
                chunk_hash=hashlib.md5(data).hexdigest(),
                data=data,
            )
            with self.assertRaises(UploadError) as ctx:
                await upload_service.merge_upload(db, self.alice, file_hash)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("缺少分片", ctx.exception.detail)

    async def test_metadata_conflict_resets_session(self):
        """同一内容换切片参数重传：不报错，旧分片被丢弃，会话按新参数更新。"""
        content = os.urandom(CHUNK)
        file_hash = hashlib.md5(content).hexdigest()
        async with self.scoped_session(self.alice) as db:
            await upload_service.init_upload(
                db,
                owner=self.alice,
                file_hash=file_hash,
                file_name="a.bin",
                file_size=len(content),
                chunk_size=CHUNK,
                chunk_count=1,
                total_hash=file_hash,
            )
            # 已有 1 片落盘
            await upload_service.receive_chunk(
                db,
                owner=self.alice,
                file_hash=file_hash,
                index=0,
                chunk_hash=hashlib.md5(content).hexdigest(),
                data=content,
            )
            # 换更大的切片重新 init：旧分片失效，返回空 uploaded
            result = await upload_service.init_upload(
                db,
                owner=self.alice,
                file_hash=file_hash,
                file_name="a.bin",
                file_size=len(content),
                chunk_size=CHUNK * 2,
                chunk_count=1,
                total_hash=file_hash,
            )
            self.assertFalse(result["hit"])
            self.assertEqual(result["uploaded"], [])
            # 会话元信息已更新为新参数
            session = await db.get(UploadSession, (file_hash, self.alice.uuid))
            self.assertEqual(session.chunk_size, CHUNK * 2)
            self.assertFalse(session.merged)

    # ------------------------------------------------------------------
    # 同名不同内容消歧
    # ------------------------------------------------------------------

    async def test_same_name_different_content_disambiguated(self):
        content_a = os.urandom(CHUNK)
        content_b = os.urandom(CHUNK)
        hash_a, result_a = await self.upload_bytes(content_a, "dup.bin", self.alice)
        hash_b, result_b = await self.upload_bytes(content_b, "dup.bin", self.alice)

        self.assertNotEqual(result_a["path"], result_b["path"])
        self.assertIn(f"_{hash_b[:8]}", result_b["path"])
        # A 的秒传仍指向原内容
        path_a = upload_service.upload_root() / result_a["path"]
        self.assertEqual(path_a.read_bytes(), content_a)

    async def test_same_name_same_content_deduplicated(self):
        content = os.urandom(CHUNK)
        _, result_first = await self.upload_bytes(content, "same.bin", self.alice)
        # 摘掉秒传索引并重置会话（模拟索引与会话状态双双丢失），merge 应复用同名同内容文件
        async with self.session() as db:
            await db.execute(sa_delete(UploadFile))
            await db.execute(sa_delete(UploadChunk))
            await db.execute(sa_delete(UploadSession))
            await db.commit()
        _, result_second = await self.upload_bytes(content, "same.bin", self.alice)
        self.assertTrue(result_second["deduplicated"])
        self.assertEqual(result_first["path"], result_second["path"])

    # ------------------------------------------------------------------
    # 脏索引摘除
    # ------------------------------------------------------------------

    async def test_stale_index_dropped_when_file_missing(self):
        content = os.urandom(CHUNK)
        file_hash, result = await self.upload_bytes(content, "gone.bin", self.alice)
        (upload_service.upload_root() / result["path"]).unlink()

        async with self.scoped_session(self.alice) as db:
            init = await upload_service.init_upload(
                db,
                owner=self.alice,
                file_hash=file_hash,
                file_name="gone.bin",
                file_size=len(content),
                chunk_size=CHUNK,
                chunk_count=1,
                total_hash=file_hash,
            )
        # 文件被删后索引摘除，回落为普通上传
        self.assertFalse(init["hit"])


if __name__ == "__main__":
    unittest.main()
