# Personal News Intelligence

个人双刊新闻系统。Cloudflare Worker 是唯一自动调度器，GitHub Actions 执行完整生产流程；无需本地电脑在线。

## 正式产品

- 北京时间 06:30：晨间科研情报。聚焦骨科与 AI，兼顾骨科临床、指南及高价值医疗 AI。质量不足时允许少发，不补写无证据内容。
- 北京时间 19:30：晚间实时新闻。覆盖国内医疗民生、国内外重大事件、科技与产业；优先 24 小时内进展，重要事件最多回看 72 小时。
- 生成完成后立即经 PushPlus 提交微信。HTML 模板按整篇文章裁剪，不截断正文。

## 生产链路

`Cloudflare Cron → GitHub workflow_dispatch → pni.production → 公开来源检索 → DeepSeek 排序/编辑/核验 → HTML → PushPlus`

公开来源包括 PubMed、Europe PMC、Crossref、官方网页和 RSS。晨报可用 Tavily 做有上限的主动检索；晚报使用 DeepSeek Search/Fetch 做缺栏补检索和正文补证。生产不计算 API 费用、不查询余额，也没有单次或月度费用门控；仍保留请求上限、超时、有限重试、事实核验和防重。

状态分支 `pni-production-state` 保存 30 天刊期及文章身份，不保存正文或凭证。每个刊期先占位；请求超时后不会自动重发。PushPlus 状态含义：

- `sent`：平台查询确认投递；
- `accepted` / `accepted_waiting_status`：平台已受理，终端投递待确认；
- `delivery_failed`：平台明确失败，正式刊期最多重试一次；
- `submission_unknown`：提交结果未知，禁止自动重试，避免重复发送。

## 调度与配置

Cloudflare UTC Cron：`30 22 * * *`（次日北京时间 06:30）、`30 11 * * *`（北京时间 19:30）。Worker 传入北京时间日期、刊期和计划时间；GitHub 仅接受 `main`、Cloudflare 开关开启、当天且两小时窗口内的请求。

GitHub Secrets：`DEEPSEEK_API_KEY`、`PUSHPLUS_TOKEN`、可选的 `PUSHPLUS_ACCESS_KEY` / `PUSHPLUS_SECRET_KEY`、按需启用的 `TAVILY_KEY`。凭证不得写入代码、日志或工件。Cloudflare 只保存 `GITHUB_DISPATCH_TOKEN` Secret。

## 验证与发布

```powershell
python -m unittest discover -s tests -v
node --test ops/cloudflare/worker.test.mjs
```

候选提交先在发布分支通过 Ubuntu/Python 3.11 全量门禁，再快进到 `main`。真实验收必须由 Cloudflare Cron 触发；验收 ID 使用独立台账键，不占用正式刊期。工件保留 7 天，去重台账保留 30 天；验收键同样按日期到期。

## 故障与回滚

先核对 Cloudflare 日志、GitHub 作业、状态分支和 PushPlus 状态，再决定是否处置。存在 `accepted` 或 `submission_unknown` 时不得人工重发。代码回滚到已验证 SHA，状态分支不回滚；恢复从下一北京时间自然刊期开始。Cloudflare 失效时恢复上一已验证 Worker；只有获授权且确认刊期未占位后才使用当日补发入口。详细步骤见 [Cloudflare 调度说明](ops/cloudflare/README.md)。
