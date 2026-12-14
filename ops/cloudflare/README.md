# PNI Cloudflare 调度

## 临时停用与恢复

2026-12-14 起 PAUSED。停用前仓库配置为 `pni-scheduler`、`PNI_DISPATCH_TARGET=production` 和下述两条 Cron，生产要求 `PNI_SCHEDULE_SOURCE=cloudflare`。无法读取线上 Worker、GitHub Variables 或 Secrets 清单。实际停用点是 GitHub Actions，详见[项目状态](../../README.md)。如需彻底停止调度请求，在该 Worker 的 Settings → Trigger Events 中移除下述两条 Cron，保留 Worker 和 Secret。暂停期间不要部署带 Cron 的 Wrangler 配置。

获准恢复双刊后按以下步骤操作。

1. 在两个刊期窗口之外核对 main、`pni-production-state` 和 Actions 队列。保留所有占位，不回滚台账，不补发暂停期间的刊期。
2. 确认 GitHub 生产 Secrets、Tavily 开关、调度变量及 Worker 调度令牌有效，核对上述生产目标。检查两条 Cron，仅补回缺失项，变更后预留至少 15 分钟。
3. 在 GitHub Actions → Daily News Push → Enable workflow 仅启用 `news-push.yml`。其余 13 个辅助工作流无需恢复。更新 README 和本节状态，从下一自然刊期核对 Worker 日志、Actions 和台账。若需再次暂停，立即禁用 Daily News Push 并检查队列。

## 探针

Cloudflare Workers Free 部署 `worker.mjs`。Wrangler 配置启用了日志和两条 UTC Cron，禁用了预览地址和公网路由。用控制台部署时，按配置文件设置这些项目。`30 22 * * *` 对应北京时间次日 06:30，`30 11 * * *` 对应当天 19:30。请在目标时刻至少 15 分钟前完成部署。

在 GitHub 创建细粒度 Token，仓库访问只选 `xuechenrenn-ops/Personal-News-Intelligence`，只设 `Actions: Read and write`（自动附带 Metadata 读取）。使用到期时间，到期前轮换。Token 只写入 Cloudflare Secret `GITHUB_DISPATCH_TOKEN`。

`PNI_DISPATCH_TARGET` 留空时，Worker 只调用 `validate.yml` 在 `ops/pni-cloudflare-probe` 分支上的只读版本。探针分支不跑新闻、不向微信发送、不读正式台账。保留晨晚各一次真实 Cron 的 Worker 日志和 GitHub 运行链接，核对计划时间、日期、刊期、接受的 run ID 与首步时间。两期均须在计划后 10 分钟内进入探针。

API 每次请求最多 8 秒，临时网络错误或可重试 HTTP 错误最多请求 3 次。常规退避 5 秒、10 秒，尊重不超过 15 秒的 Retry-After。鉴权和参数错误直接结束。日志包含刊期、尝试次数及受理运行 ID；没有响应正文或凭证。

## 正式生产

1. 合入通过 Ubuntu 门禁的候选版本；切换前确认没有在途作业。
2. Worker 设置 `PNI_DISPATCH_TARGET=production`，GitHub 仓库设置 `PNI_SCHEDULE_SOURCE=cloudflare`。变更 Cron 后至少预留 15 分钟传播时间。
3. 生产保持同一串行并发组和刊期占位。接受但投递状态未知时保留正式记录，不因调度重试重发。
4. 连续验收七天 14 期。目标为计划后 10 分钟内进入生产，每期在完成后立即提交推送，核对微信实收和正式台账。零漏发、零重复、零跨日错发。

回滚时恢复上一已验证 Worker 版本及常规两条 Cron。GitHub 当前没有原生自动 schedule；不要仅清除 `PNI_SCHEDULE_SOURCE` 后误认为已有备用自动调度。切换或回退前核对当期状态及在途任务，保留生产状态分支；已占位刊期继续防重。
