"""断点续传 + 秒传的数据库模型（数据权限隔离版，设计方案 §7 阶段三）。

归属语义（内容寻址 + 按用户隔离）：
- upload_sessions：上传会话，PK (file_hash, owner_user_uuid)——同一内容
  每个用户一个会话，互不干扰（不再跨用户复用续传状态）。创建时快照
  归属（owner_user_uuid / dept_id）。不继承 DataScopedMixin：会话是
  传输协议状态而非业务数据，且后台清理任务无数据范围上下文
  （fail-closed 会让清理失效）；隔离由复合主键天然保证。
- upload_chunks：已落盘分片，复合外键跟随会话；同上不继承 Mixin。
- upload_files：秒传索引，继承 DataScopedPkMixin（owner 进主键）并纳入
  全局行级过滤——秒传命中与下载按数据范围裁剪：跨范围用户对同一内容
  不会被"知道哈希即可秒传"绕过，必须自己完整上传后才能访问。
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.sql import func

from .common import Base
from .data_scope import DataScopedPkMixin


class UploadSession(Base):
    __tablename__ = "upload_sessions"

    file_hash = Column(String(32), primary_key=True)
    # 归属快照：会话按用户隔离，创建时固化（调岗不追溯）
    owner_user_uuid = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.uuid", ondelete="CASCADE"),
        primary_key=True,
    )
    dept_id = Column(
        Integer,
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    file_name = Column(String(512), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    chunk_size = Column(Integer, nullable=False)
    chunk_count = Column(Integer, nullable=False)
    total_hash = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False
    )
    merged = Column(Boolean, default=False, nullable=False)
    merged_path = Column(String(1024), nullable=True)
    last_error = Column(String(256), nullable=True)


class UploadChunk(Base):
    __tablename__ = "upload_chunks"

    file_hash = Column(String(32), primary_key=True)
    owner_user_uuid = Column(Uuid(as_uuid=True), primary_key=True)
    chunk_index = Column(Integer, primary_key=True)
    chunk_hash = Column(String(32), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["file_hash", "owner_user_uuid"],
            ["upload_sessions.file_hash", "upload_sessions.owner_user_uuid"],
            ondelete="CASCADE",
        ),
    )


class UploadFile(DataScopedPkMixin, Base):
    __tablename__ = "upload_files"

    file_hash = Column(String(32), primary_key=True)
    # owner_user_uuid / dept_id 来自 DataScopedPkMixin（owner 进主键）
    path = Column(String(1024), nullable=False)
    file_name = Column(String(512), nullable=False)
    size = Column(BigInteger, nullable=False)
    merged_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
