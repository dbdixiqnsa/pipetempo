# PipeTempo · Python 任务调度平台

[English](README.md) · **简体中文**

用 PipeTempo 把多个 Python 脚本串成一条流水线，在浏览器里调整执行顺序、设置运行时间、查看实时日志和每一步的返回值。**脚本型**适合定时采集、数据清洗和报表生成，**服务型**适合持续监听请求或消费消息。

[快速启动](#快速启动) · [第一条流水线](#第一条流水线) · [定时运行](#定时运行) · [常驻服务](#常驻服务) · [本地开发](#本地开发)

![流水线列表中的六个气象示例，卡片展示运行状态、耗时和下次执行时间](docs/images/pipelines.png)

## 快速启动

安装 Docker 和 Docker Compose 后，在项目根目录运行以下命令。也可以按[本地开发](#本地开发)的步骤直接运行源码。

```sh
docker compose up --build -d
```

打开 [本机控制台](http://127.0.0.1:8000)。首次启动会自动初始化 SQLite 数据库，流水线列表为空。上图的气象任务是演示示例，可以跟着下方教程创建其中的「温度统计」。

> **使用范围**　平台可直接上传并执行 Python 代码。Compose 默认仅绑定本机端口。多人使用时，请在反向代理上为网页、API 和 WebSocket 配置访问控制。

## 第一条流水线

这个示例用两个阶段处理 5 个温度样本。第一步返回列表，第二步接收这个列表并计算平均值。运行后应得到 **22.0 °C**。

### 1. 创建脚本型流水线

在左侧选择 **流水线** → **创建流水线**，选中 **脚本型**，名称填「温度统计」，点击 **创建**。

<img src="docs/images/create.png" width="500" alt="创建流水线窗口，类型为脚本型，名称为温度统计">

### 2. 准备两个 Python 文件

将下面两段代码分别保存为 UTF-8 编码的 `.py` 文件。PipeTempo 沿用上游的 `plombery` 模块名。每个文件只定义一个带 `@task` 装饰器的函数。

**`readings.py`** 返回 5 个摄氏温度样本。

```python
from plombery import get_logger, task


@task
def readings():
    values = [18, 21, 24, 25, 22]
    get_logger().info("读取了 %d 个温度样本", len(values))
    return values
```

**`summarize.py`** 通过第一个参数 `values` 接收上一阶段的返回值。

```python
from plombery import get_logger, task


@task
def summarize(values):
    mean = sum(values) / len(values)
    get_logger().info("平均温度为 %.1f °C", mean)
    return {"count": len(values), "mean_c": mean}
```

### 3. 上传并确认顺序

在 **阶段脚本** 下方，填写可选备注，再点击 **上传脚本** 选择文件。按下表顺序上传两次，延迟和开始时刻都留空。

| 顺序 | 文件 | 示例备注 |
| --- | --- | --- |
| 1 | `readings.py` | 读取温度样本 |
| 2 | `summarize.py` | 计算平均温度 |

![阶段脚本面板，readings.py 排在 summarize.py 上方，底部有上传脚本按钮](docs/images/stages.png)

阶段从上到下执行。顺序有误时，拖动每行左侧的手柄调整。修改脚本后，重新上传同名文件即可替换该阶段，并保留顺序、备注和时序设置。

### 4. 运行并核对结果

点击右上角的 **手动运行**，在弹窗中点击 **运行**。页面会自动跳转到运行详情。等状态变为 **已完成**，在日志中找到 `平均温度为 22.0 °C`。

![运行详情显示两个阶段均成功，最后一条日志给出平均温度 22.0 °C](docs/images/run.png)

点击第二个任务右侧的 **数据** 查看返回值，也可以点击 **下载** 保存结果。

```json
{"count": 5, "mean_c": 22.0}
```

如果结果不符合预期，先打开第一个任务的 **数据**，确认它返回了 `[18, 21, 24, 25, 22]`，再按任务或日志级别筛选消息。历史结果可从左侧 **运行记录** 重新打开。

## 定时运行

返回「温度统计」详情页，在 **运行计划** 中设置每天执行 4 次。

1. 勾选 **每天运行**，在快捷设置中输入 `6`，点击 **应用**。
2. 核对生成的时间点为 `00:00`、`06:00`、`12:00`、`18:00`。也可以点击 **添加** 自选时间。
3. 点击 **保存** 使计划生效，检查下方的 **下次运行** 和倒计时。

<img src="docs/images/schedule.png" width="510" alt="已保存的每日计划，每 6 小时运行一次，共 4 个时间点">

每日计划按服务器时区执行，Docker 镜像默认为 `Asia/Shanghai`。点击 **暂停** 可保留时间点，之后用 **恢复运行** 重新启用。只运行一次时，取消勾选 **每天运行**，选择开始日期和时间后保存。

同一脚本在不同计划时刻启动的批次可以同时运行。若多个批次写入同一个文件，请为每次运行使用独立的文件名。

## 常驻服务

新建一条 **服务型** 流水线，上传 [demo_service.py](scripts/demo_service.py)，点击 **启动服务**。打开运行日志，在服务所在的主机或容器内访问日志中的 `/health` 地址，即可看到状态和进程信息。

服务型流水线一次运行一个实例。多阶段服务应把持续监听的入口放到最后。点击 **停止服务** 可结束当前实例，已启用的计划仍会在下个时间点启动服务。

## 本地开发

准备 Python 3.12 或 3.13、uv、Node.js 22.12+ 和 pnpm 10.19.0。在项目根目录依次执行以下命令。

```sh
uv sync --dev --python 3.13
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend build
uv run python app.py
```

后端在 [本机控制台](http://127.0.0.1:8000) 提供构建好的页面，静态文件位于 `src/plombery/static/`。开发前端时，在另一个终端运行 `pnpm --dir frontend dev`，打开 [Vite 开发页面](http://localhost:5173)。运行后端测试使用 `uv run python -m pytest`。

### 数据存放位置

| 内容 | 从源码启动 | Docker Compose 宿主机目录 |
| --- | --- | --- |
| 流水线定义、计划与运行记录 | `plombery.db` | `data/plombery.db` |
| 上传的阶段脚本 | `uploaded_pipelines/` | `data/uploaded_pipelines/` |
| 运行日志和输出 | `.data/` | `data/.data/` |

可通过 `DATABASE_URL` 指定数据库连接，通过 `DATA_PATH` 指定脚本和运行数据的根目录。编写更多阶段时，可参考[阶段脚本编写指南](pipeline_creation_prompt.md)。

## 许可证

本项目基于 [Plombery](https://github.com/lucafaggianelli/plombery)，采用 [MIT 许可证](LICENSE)。
