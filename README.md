# PipeTempo · Python Task Scheduler

**English** · [简体中文](README.zh-CN.md)

With PipeTempo, you can chain Python scripts into a pipeline, arrange the stages in your browser, and run them on a schedule. Follow live logs and inspect the output of each stage. Use **script pipelines** for batch jobs such as data collection and reporting, or **service pipelines** for long-running processes such as HTTP servers and message consumers.

[Quick start](#quick-start) · [Your first pipeline](#your-first-pipeline) · [Scheduled runs](#scheduled-runs) · [Long-running services](#long-running-services) · [Local development](#local-development)

![Six weather pipelines showing their latest status, duration, and next scheduled run](docs/images/pipelines.png)

## Quick start

Install Docker and Docker Compose, then run this command from the project root. To run from source, see [Local development](#local-development).

```sh
docker compose up --build -d
```

Open the [local dashboard](http://127.0.0.1:8000). On first startup, PipeTempo creates a SQLite database and starts with an empty pipeline list. The screenshot shows sample weather pipelines. The tutorial below walks you through building the first one.

> **Access control** — Anyone with access to PipeTempo can upload and execute Python code. The default Compose configuration binds the port to the local machine. For shared deployments, configure your reverse proxy to restrict access to the web UI, API, and WebSocket endpoint.

## Your first pipeline

Build a two-stage pipeline that reads five temperatures and calculates their average. The expected result is **22.0 °C**. The interface is in Chinese, so the steps include the labels shown on screen.

### 1. Create a script pipeline

Select **Pipelines (流水线)** in the sidebar, then **Create pipeline (创建流水线)**. Choose **Script (脚本型)**, enter `Temperature statistics` in the **Name (名称)** field, and click **Create (创建)**. The screenshots use the Chinese name `温度统计`.

<img src="docs/images/create.png" width="500" alt="Create pipeline dialog with the script type selected and the name set to 温度统计">

### 2. Prepare two Python files

Save each code block as a separate UTF-8 encoded `.py` file. Each file must define exactly one function decorated with `@task`. PipeTempo uses the upstream Python module name `plombery` for imports.

**`readings.py`** returns five temperature readings in degrees Celsius.

```python
from plombery import get_logger, task


@task
def readings():
    values = [18, 21, 24, 25, 22]
    get_logger().info("Read %d temperature samples", len(values))
    return values
```

**`summarize.py`** receives the first stage’s return value as its first argument, `values`.

```python
from plombery import get_logger, task


@task
def summarize(values):
    mean = sum(values) / len(values)
    get_logger().info("Average temperature is %.1f °C", mean)
    return {"count": len(values), "mean_c": mean}
```

### 3. Upload the stages in order

Under **Stage scripts (阶段脚本)**, enter an optional note and click **Upload script (上传脚本)** to select a file. Repeat for the second file. Leave the delay and start time blank for both stages.

| Order | File | Suggested note |
| --- | --- | --- |
| 1 | `readings.py` | Read temperature samples |
| 2 | `summarize.py` | Calculate the average |

![Stage scripts panel with readings.py above summarize.py and the upload button at the bottom](docs/images/stages.png)

Stages run from top to bottom. Drag the handle on the left of a row to change the order. Uploading a file with the same name replaces that stage’s code and preserves its position, note, and timing settings.

### 4. Run the pipeline and check the result

Click **Run manually (手动运行)** in the upper right, then **Run (运行)** in the dialog. PipeTempo opens the run details page. When the status changes to **Completed (已完成)**, look for `Average temperature is 22.0 °C` in the logs. The screenshot shows the same result with Chinese log messages.

![Completed run showing both successful stages and a final log message with the average temperature of 22.0 °C](docs/images/run.png)

Click **Data (数据)** next to the second task to inspect its return value. Click **Download (下载)** to save it.

```json
{"count": 5, "mean_c": 22.0}
```

If the result differs, check that the first task returned `[18, 21, 24, 25, 22]`, then filter the logs by task or log level. To revisit a run, open **Run history (运行记录)** in the sidebar.

## Scheduled runs

Return to the pipeline details page and find **Schedule (运行计划)**. To run the pipeline four times a day, follow these steps.

1. Select **Run daily (每天运行)**, enter `6` in the hourly interval field, and click **Apply (应用)**.
2. Check that the time slots are `00:00`, `06:00`, `12:00`, and `18:00`. You can also use **Add (添加)** to choose individual times.
3. Click **Save (保存)** to activate the schedule. Check **Next run (下次运行)** and the countdown below it.

<img src="docs/images/schedule.png" width="510" alt="Saved daily schedule with four time slots at six-hour intervals">

Daily schedules use the server’s time zone. The Docker image defaults to `Asia/Shanghai`. Use **Pause (暂停)** to keep the time slots and **Resume (恢复运行)** to enable them again. For a one-time run, clear **Run daily**, choose a start date and time, and save.

Scheduled runs of the same script can overlap. If multiple runs write to disk, use a distinct output filename for each run.

## Long-running services

Create a **Service (服务型)** pipeline, upload [demo_service.py](scripts/demo_service.py), and click **Start service (启动服务)**. Open the run logs and request the listed `/health` URL from the host or container running the service. The response includes the service status and process ID.

A service pipeline runs one instance at a time. In a multi-stage service, put the long-running listener last. **Stop service (停止服务)** ends the current instance. An enabled schedule can start it again at the next scheduled time.

## Local development

Install Python 3.12 or 3.13, uv, Node.js 22.12 or later, and pnpm 10.19.0. Run these commands from the project root.

```sh
uv sync --dev --python 3.13
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend build
uv run python app.py
```

The backend serves the [built UI](http://127.0.0.1:8000) from `src/plombery/static/`. For frontend development, run `pnpm --dir frontend dev` in a second terminal and open the [Vite development server](http://localhost:5173). Run the backend tests with `uv run python -m pytest`.

### Data storage

| Contents | Running from source | Docker Compose host path |
| --- | --- | --- |
| Pipeline definitions, schedules, and run history | `plombery.db` | `data/plombery.db` |
| Uploaded stage scripts | `uploaded_pipelines/` | `data/uploaded_pipelines/` |
| Logs and task outputs | `.data/` | `data/.data/` |

Set `DATABASE_URL` to configure the database connection and `DATA_PATH` to choose the root directory for scripts and run data. For more examples, see the [stage scripting guide (Chinese)](pipeline_creation_prompt.md).

## License

PipeTempo builds on [Plombery](https://github.com/lucafaggianelli/plombery) and is available under the [MIT License](LICENSE).
