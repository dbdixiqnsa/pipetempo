"""测试阶段脚本。

用途：在「阶段脚本」面板用「上传脚本」上传到任意流水线（例如 /pipelines/test）
作为一个阶段，运行约 5 秒。输出刻意覆盖「单行 / 多行 / 超长单行 / 带堆栈」
与「DEBUG / INFO / WARNING / ERROR / CRITICAL」各组合的日志，用于验证日志
查看器的渲染：多行换行、行高自适应不重叠、超长行折行、堆栈展示，以及运行
计时与任务输出。

约束（由上传校验强制）：
  * 只能定义恰好一个 @task；
  * 不能调用 register_pipeline（流水线由多个阶段在外部拼装）；
  * 不能使用相对导入。
"""

import asyncio
import random

from plombery import task
from plombery.logger import get_logger


def _multi_line(title: str, n: int) -> str:
    """构造用 \\n 分隔的多行字符串：首行标题，其后 n 行带缩进的编号内容
    （前导缩进可验证查看器是否保留空白）。"""
    body = "\n".join(
        f"  · 第 {i} 行：示例内容 {random.randint(1000, 9999)}" for i in range(1, n + 1)
    )
    return f"{title}\n{body}"


@task
async def test_logs():
    """运行约 5 秒，覆盖单行与多行日志（各级别），最后返回汇总结果。

    `get_logger()` 读取当前任务上下文，日志会自动归到本阶段名下。
    """
    logger = get_logger()

    # ---- 单行日志：各级别各一条 ----
    logger.info("单行 INFO：测试任务开始，预计运行约 5 秒")
    logger.debug("单行 DEBUG：已进入任务上下文，准备按秒推进进度")
    logger.warning("单行 WARNING：模拟一次可恢复的告警")
    logger.error("单行 ERROR：模拟一条普通错误（任务不会因此失败）")
    logger.critical("单行 CRITICAL：模拟一条严重级别日志")

    # ---- 多行日志：各级别各一条（用 \n 分隔，验证换行与行高自适应不重叠）----
    logger.info(
        "多行 INFO：\n第一行：任务进度将按秒推进\n第二行：每秒一条进度\n第三行：结束后还有更多多行示例"
    )
    logger.debug(_multi_line("多行 DEBUG：带缩进的多行细节", 4))
    logger.warning(_multi_line("多行 WARNING：分行列举的告警要点", 3))

    # ---- 超长单行日志：验证长行折行（break-words），不横向溢出 ----
    logger.info(
        "超长单行 INFO："
        + "这段文字会被反复拼接成一条很长的单行日志，用于测试查看器遇到超长行时能否正确折行而不横向溢出。"
        * 6
    )

    total_steps = 5
    for step in range(1, total_steps + 1):
        logger.info("进度 %d/%d —— 已运行约 %d 秒", step, total_steps, step)

        if step == 3:
            logger.debug("第 %d 步细节：随机采样值 = %.4f", step, random.random())

        if step == 4:
            # 带堆栈的错误日志：捕获后记录，任务仍继续并最终成功（不会失败）。
            try:
                raise ValueError("模拟一次可捕获的错误，用于测试堆栈日志展示")
            except ValueError as e:
                logger.error("第 %d 步捕获到异常：%s", step, e, exc_info=e)

        await asyncio.sleep(1)

    # ---- 多行 ERROR（不含堆栈）：验证 ERROR 多行的换行 ----
    logger.error(
        "多行 ERROR：\n第一行：错误概要\n第二行：可能的原因\n第三行：建议的处理方式"
    )

    logger.info("测试任务结束：单行 / 多行 / 超长行 / 堆栈日志均已覆盖")
    return {
        "status": "ok",
        "duration_seconds": total_steps,
        "coverage": {
            "single_line_levels": ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
            "multi_line_levels": ["DEBUG", "INFO", "WARNING", "ERROR"],
            "extras": ["超长单行折行", "带堆栈 ERROR"],
        },
        "note": "测试任务已完成，覆盖单行 / 多行 / 超长行 / 堆栈日志。",
    }
