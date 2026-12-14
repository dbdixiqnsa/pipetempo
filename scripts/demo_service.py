"""上传到服务型流水线，用运行日志和 GET /health 验证启停。"""

import json
import os
import time
from wsgiref.simple_server import make_server

from plombery import get_logger, task


@task
def demo_service():
    """持续提供本机健康检查，每 10 秒记录一次心跳。"""
    logger = get_logger()
    pid = os.getpid()
    started = time.monotonic()

    def health(environ, start_response):
        if environ["PATH_INFO"] != "/health":
            start_response("404 Not Found", [("Content-Type", "text/plain")])
            return [b"Not found\n"]
        body = {"status": "ok", "pid": pid, "uptime_seconds": int(time.monotonic() - started)}
        start_response("200 OK", [("Content-Type", "application/json")])
        return [json.dumps(body).encode("utf-8")]

    # 端口 0 由系统分配，方便在同一台机器上测试多个实例。
    with make_server("127.0.0.1", 0, health) as server:
        logger.info("测试服务已启动，PID=%s，健康检查 http://127.0.0.1:%s/health", pid, server.server_port)
        next_heartbeat = started + 10
        while True:
            server.timeout = max(0, next_heartbeat - time.monotonic())
            server.handle_request()
            now = time.monotonic()
            if now >= next_heartbeat:
                logger.info("服务心跳，已运行 %d 秒", int(now - started))
                next_heartbeat = now + 10
