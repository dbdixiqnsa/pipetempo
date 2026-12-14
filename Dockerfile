# syntax=docker/dockerfile:1

###############################################################################
# Stage 1 — 构建前端（React + Vite），产物输出到 src/plombery/static/
###############################################################################
FROM node:20-slim AS frontend

# 关闭 corepack 的交互式下载确认，避免构建时挂起
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0

# 启用与 frontend/package.json -> packageManager 一致的 pnpm
RUN corepack enable && corepack prepare pnpm@10.19.0 --activate

WORKDIR /build/frontend

# 先装依赖，利用 Docker 层缓存（仅 package.json 变化才重装）
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

# 拷入源码并构建；vite.config.ts 的 outDir 指向 ../src/plombery/static，
# 故产物落在 /build/src/plombery/static
COPY frontend/ ./
RUN pnpm build

###############################################################################
# Stage 2 — 运行时：安装 plombery 包 + 预装常用依赖
###############################################################################
FROM python:3.12-slim AS runtime

# 时区：slim 基础镜像默认不含 tzdata、/etc/localtime 指向 UTC。在这种环境下
# docker-compose 里的 TZ=Asia/Shanghai 会被忽略，APScheduler 退回 UTC 解析 cron/
# daily/interval 触发器（例如“每天 09:00”实际在 17:00 北京时间触发，晚 8 小时）。
# 装上 tzdata 并把系统时区指向上海后，TZ 才真正生效，日志时间戳也随之正确。
ENV TZ=Asia/Shanghai
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && \
    ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && \
    echo $TZ > /etc/timezone && \
    rm -rf /var/lib/apt/lists/*

# PYTHONPATH=/app/src：让运行时从源码树导入 plombery（而非 site-packages），
# 这样 api/middlewares.py 解析的 static 目录、alembic 迁移目录、邮件模板都
# 指向源码树中已注入前端构建产物的位置 —— 与本地 `python app.py`（PYTHONPATH=src）一致。
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# 1) 先装常用额外依赖（独立层：改 requirements-extras.txt 不触发重装 plombery）
COPY requirements-extras.txt ./
RUN pip install -r requirements-extras.txt

# 2) 拷入包元数据与源码
COPY pyproject.toml README.md MANIFEST.in ./
COPY src/ ./src/

# 3) 覆盖前端构建产物（必须在 pip install . 之前，以便 MANIFEST.in 把静态文件打进包）
COPY --from=frontend /build/src/plombery/static ./src/plombery/static

# 4) 安装 plombery 及其核心依赖
RUN pip install --no-cache-dir .

# 运行期默认配置：数据目录与 SQLite 库都落在持久化目录 /app/data 下
ENV DATA_PATH=/app/data \
    DATABASE_URL=sqlite:////app/data/plombery.db

RUN mkdir -p /app/data

EXPOSE 8000

# slim 镜像没有 curl/wget，用 Python 做健康检查
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)" || exit 1

# 生产启动：不用 app.py（它硬编码了 reload=True，仅本地开发用）
CMD ["uvicorn", "plombery:get_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
