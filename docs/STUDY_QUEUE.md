# 下载之后，按课次交接

下载选择与学习整理范围分开配置：可以同步全部课程，但只把指定课程和课型交给学习整理。队列只保存来源索引和处理状态，不把学校材料上传到 GitHub。

## 三个自然日，不是三个上课日

假设周五下载了下周二的课件。周六复核时，窗口只到周一；周日再复核，周二的课件就会出现，即使周日没有新下载。

`study_window.py` 按北京时间取今天及未来两天。文件必须对应已核实课表中的课程和课次；取消、暂定或课表来源已变化的课次不进入待派发范围。每次复核读取一次课表，建批、准备发送时会重新核对。

课表、来源映射和路由均保存在本机 `.state/study-handoff/`。未配置课表门时保持原有队列行为；启用 `study_window.require_timetable` 后必须提供真实来源，不猜测日期。

## 常用命令

在项目目录运行。`init` 首次运行时将已有资料记为基线；已有队列时不会覆盖。之后用 `scan` 查找新增或更新来源。

```powershell
python study_queue.py init
python study_queue.py scan
python study_queue.py review
python study_queue.py status
```

`review` 会列出可交接资料（`ready`）、尚未匹配课次的资料（`needs_mapping`）和每堂课已匹配的来源（`class_coverage`）。发现 `needs_source_review: true` 时，先核对课表和映射；没有匹配记录并不意味着老师还没发资料。

`summary_policy` 可分别选择 Lecture 与 Practical 的课程列表。`theory_only_course_ids` 里的课程始终按理论课处理，不必再填进 Lecture 列表。整理规则不会改变下载范围。

### 配置可选课表门

在 `.state/study-handoff/routing.json` 中配置下面的结构。`course-a`、`course-b` 应替换为本机课程 ID；启用课程/课型策略时同时启用课表门并完成来源映射。

```json
{
  "study_window": {"require_timetable": true},
  "summary_policy": {
    "enabled": true,
    "lecture_course_ids": ["course-a", "course-b"],
    "guidance_practical_course_ids": ["course-b"],
    "theory_only_course_ids": []
  }
}
```

`timetable.json` 使用 `{"events": [...]}`，每个课次包含 `id`、`course_id`、`date`（`YYYY-MM-DD`）、`kind`（如 `Lecture` 或 `Practical`），以及 `source` 的 `path`、`sha256`、`reference`。后者分别指本机保存的官方课表、该文件摘要和课次所在页/行；课表变化后应重新核对来源。`cancelled` 和 `tentative` 可排除取消或暂定课次。

核对完资料与课次的对应关系后，用 `map --ids SOURCE_ID --event-ids EVENT_ID` 保存映射，再运行 `review`。这些索引需要由使用者或已有协调流程提供，本程序不会自行抓取课表或猜测日期。

使用 `batch --lane lecture|guidance --ids ...` 建批；`sending` 应在发送前记录，确认目标已接收后才标 `sent`。程序准备批次，不会自行创建聊天或替用户发送消息。接收方和发送方式须由实际运行环境配置。

## 收到不等于完成

`sent` 只表示交接已送达。`completed` 需要匹配批次与来源的成果回执、PDF 校对记录，以及协调方独立取得的 Drive 文件和父目录读回证据。Drive 元数据能核对归档存在与位置，不能证明远端文件内容与本地逐字节相同。

运行 `python study_queue.py reconcile` 时，程序会核对本地 `.state/study-handoff/drive-verifications/<批次 ID>.json` 中的读回记录，检查文件类型、大小、父目录和回收站状态。它不会自行连接 Drive。

- 原始字段 `mimeType`、`parents`、`name` 和连接器字段 `mime_type`、`parent_ids`、`title` 均可读取。
- 若元数据省略 `trashed`，需在 `untrashed_queries` 中保留实际的 `google_drive.search` 查询和结果。查询必须以 `trashed = false and …` 开头，不能用 `or` 放宽条件。文件和父目录各自的 ID 都要有对应证据；明确标为已删除的对象不能靠搜索结果通过。

暂时取消勾选某门课只会让其待整理资料退出当前可选范围，重新勾选后可继续复核。已暂停、跳过或发送的条目不会自动重新派发。对账时，旧回执也不会把已暂停、阻塞或跳过的批次改成已完成。

## 定时同步与队列

没有运行过 `study_queue.py init`，间隔任务和每日任务都只下载。已有队列时，两种任务都会在同步成功或部分成功后扫描新资料。即使本次无需下载，仍会复核队列里已有的资料。定时任务不会自行派发批次。

下载结束时若队列正忙，程序会先保存下载结果，标记 `queue_scan_pending`。下一次触发时补扫；如果仍在同一小时（每日任务为同一天），不会为补扫再下载一次。

间隔任务按北京时间的开始小时去重，记录在 `.state/scheduled-sync.json` 的 `handled_hour`。成功、部分同步、暂停或需要登录都算本小时已处理；失败和中断允许下一次触发重试。运行以下命令可查看此刻触发是否会下载：

```powershell
.\.venv\Scripts\python.exe daily_sync.py --interval --dry-run
```

此命令只读本机记录，`due` 为真表示本小时还没处理。要确认 Windows 任务是否启用、下次何时运行，用 `.\schedule.ps1 -Action status`。

## 可选每日入口

只想查看今天是否需要运行，可在项目目录执行下列命令。它不会启动浏览器、写状态或安装计划任务。

```powershell
.\.venv\Scripts\python.exe daily_sync.py --dry-run
```

如需改为每天一次，运行 `.\install-daily-catchup.ps1`。它在本机时间 20:00 和用户登录时触发，按北京时间判断是否补跑。安装成功后会停用同一目录的间隔任务；加 `-VerifyOnly` 时只检查已安装任务。切回间隔同步时，先运行 `.\schedule.ps1 -Action remove`，再在设置里启用自动同步并保存。

每天的结果保存在 `.state/study-handoff/daily-sync.json`。查看 `status` 和 `complete` 判断是否完成；`handled_date` 用于避免同日重复运行，部分同步、暂停或需要登录也会记为当天已处理。零页失败和中断不计入已处理，可在下一次触发时重试。需要重新登录时，直接运行 `START.cmd`。

## 公开分发范围

只分发程序、模拟测试和通用配置。不要提交 `config.json`、`.state/`、课表、真实聊天/日历/Drive ID、下载文件、日志或成果回执。

## English overview

The study queue separates downloaded course selection from summary routing. Its optional timetable gate uses today plus the next two Shanghai calendar days, revisits early downloads when their classes enter that window, and leaves cancelled or unverifiable classes out of dispatch. `sent` means delivered, not completed; completion needs output and independent archive evidence. The queue prepares batches but does not send messages by itself. The optional daily scheduler changes local Windows tasks only when explicitly installed. All accounts, routing IDs, timetables and course files stay local.
