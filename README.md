# Console Server

FastAPI 控制台服务器项目。

## 功能特性

- FastAPI 框架 + PostgreSQL 异步数据库（SQLAlchemy ORM）
- 用户、角色、权限（RBAC）管理 API
- JWT 登录与会话管理：访问 / 刷新令牌、HttpOnly Cookie、CSRF 防护、会话撤销
- DeepSeek AI 流式对话接口
- 示例数据接口：`/api/v1/list/table-list` 为前端 `/list/table-list` 页面提供 mock 数据

## 文档

| 文档 | 内容 |
| --- | --- |
| [后端启动教程](docs/后端启动教程.md) | 首次启动、多环境部署、数据库初始化、常见问题 |
| [Docker 部署教程](docs/Docker部署教程.md) | 预发 / 生产的容器部署 |
| [用户与角色管理接口](docs/用户与角色管理接口.md) | 用户、角色 CRUD 及列表搜索接口 |
| [权限管理接口](docs/权限管理接口.md) | 权限 CRUD 接口及默认用户、角色、权限 |
| [权限设计与数据库初始化](docs/权限设计与数据库初始化.md) | RBAC 授权模型、删除保护、初始化 SQL |
| [登录会话与令牌](docs/登录会话与令牌.md) | JWT、UUID、会话管理与密钥配置 |
| [DeepSeek 流式对话接入](docs/DeepSeek流式对话接入.md) | AI 对话的配置、数据库增量 SQL 及授权 |
| [数据表总览](docs/数据表总览.md) | 数据库表结构总览 |
| [数据权限设计方案](docs/数据权限设计方案.md) | 部门数据权限（Data Scope）设计 |

## 本地启动

### 启动 PostgreSQL

1. 使用 docker-compose 启动 PostgreSQL：

```bash
docker compose up -d
```

2. 或使用 docker 直接启动：

```bash
docker run -d --name my-postgres-18 \
  -e POSTGRES_PASSWORD=123456 \
  -p 5432:5432 \
  -v ~/postgres-data:/var/lib/postgresql \
  postgres:latest
```

> PostgreSQL 18+ 镜像的数据目录改为 `/var/lib/postgresql`（与 pg_ctlcluster 兼容的结构）。

### 使用 uv

```bash
uv sync                                  # 安装 Python 版本、创建虚拟环境及依赖

source ./.venv/bin/activate              # 激活虚拟环境（Windows: source ./.venv/Scripts/activate）

bash scripts/start.sh dev                # 启动开发环境
```

## 多环境启动

开发、预发、生产和 Docker 共用 `scripts/start.sh`：

| 环境 | 启动命令 | 自动读取的配置 |
| --- | --- | --- |
| 开发 | `bash scripts/start.sh dev` | `.env.dev`，不存在时读取 `.env` |
| 预发 | `bash scripts/start.sh pre` | `.env.pre` |
| 生产 | `bash scripts/start.sh prod` | `.env.prod` |
| 测试 / 自定义 | `bash scripts/start.sh test` / `uat` | `.env.test` / `.env.uat` |

```bash
# 复制示例配置后填写数据库连接及 SECRET_KEY
cp .env.example .env.dev && bash scripts/start.sh dev

# Docker 部署（与后端统一编排，详见 Docker 部署教程）
bash scripts/start.sh prod --docker up -d --build
```

环境选择、配置优先级、环境变量说明等细节见 [后端启动教程](docs/后端启动教程.md) 第 5 节。

## 部署（测试 / 预发 / 生产）

测试、预发、生产均通过统一入口容器化部署，命令格式为 `bash scripts/start.sh <环境> --docker`，会自动选择 `docker-compose.deploy.yaml` 和对应环境文件（`.env.test` / `.env.pre` / `.env.prod`）。

### 1. 准备环境配置

```bash
cp .env.prod.example .env.prod    # 各环境分别复制示例文件
chmod 600 .env.pre .env.prod      # 环境文件不提交 Git
```

每个环境必须显式填写 `DATABASE_URL` 和 `SECRET_KEY`（≥32 字节随机密钥，可用 `python3 -c 'import secrets; print(secrets.token_urlsafe(64))'` 生成），并按需配置 `AUTH_ALLOWED_ORIGINS`（前端 Origin）和 `COOKIE_SECURE`。

### 2. 初始化数据库

首次部署先创建各环境独立的空库并导入初始化 SQL（包含重建语句，只用于空库）：

```bash
psql "postgresql://用户@数据库主机:5432/console_prod" -v ON_ERROR_STOP=1 -f sql/init.sql
```

### 3. 构建镜像并启动

```bash
# 后端镜像
docker build -t console-api:release .

# 启动（CONSOLE_IMAGE 指定镜像；不带 --no-build 时由 Compose 本地构建）
CONSOLE_IMAGE=console-api:release bash scripts/start.sh prod --docker up -d --no-build

# 验证健康检查
curl --fail http://127.0.0.1:8000/api/health
```

### 4. 前端部署（console-web）

`docker-compose.deploy.yaml` 已包含前端 `web` 服务（Nginx 托管静态资源，同源反向代理 `/api` 与 `/socket.io` 到后端），与后端共用一套编排：

```bash
# 首次或更新前端镜像（在 console-api 目录执行，构建上下文为 ../console-web）
CONSOLE_IMAGE=console-api:release CONSOLE_WEB_IMAGE=console-web:local \
  bash scripts/start.sh prod --docker up -d --build

# 前端已构建好镜像时，直接启动前后端
CONSOLE_IMAGE=console-api:release CONSOLE_WEB_IMAGE=console-web:local \
  bash scripts/start.sh prod --docker up -d --no-build
```

前端访问端口默认映射宿主机 `80`，可通过环境变量覆盖：`WEB_PORT`（宿主机端口）和 `WEB_BIND_ADDRESS`（绑定地址，默认 `0.0.0.0`）。

### 同主机部署多套环境

环境参数区分 Compose 项目名，用不同端口即可并行运行：

```bash
HOST_PORT=8001 WEB_PORT=8002 CONSOLE_IMAGE=console-api:release \
  bash scripts/start.sh pre --docker up -d --no-build
```

镜像构建细节、`docker run` 独立启动、日志与发布流程见 [Docker 部署教程](docs/Docker部署教程.md)。
