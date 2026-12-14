# Personal News Intelligence

## PAUSED（临时停用） · 2026-12-14

暂停持续 API 消耗，待后续重新评估项目价值及运行成本。下文描述启用时的生产链路。

- 停用前 main 为 `039d128d6323f9e80fa14dee0a3011f7bd8a775b`。12 月 14 日晨晚两刊均已执行，台账均为 `accepted_waiting_status`，不得重发。
- 已在 GitHub Actions 手动停用 14 个工作流，包括 `news-push.yml` 和所有引用 API 或推送凭证的诊断、实验、预览、验收及测试入口。原有 17 个工作流均为 active，仅保留免费发现、来源检查及验证启用。检查时无在途或排队任务。暂停期间不要重跑历史任务。
- 无 Cloudflare 管理权限，未修改或核实线上 Cron。Worker 仍可能发出调度请求，GitHub 已禁用目标工作流。未改动业务代码、变量、凭证或生产台账。详见[停用与恢复](ops/cloudflare/README.md#临时停用与恢复)。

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

## 历史发布与观察记录

- 正式入口为 [main](https://github.com/xuechenrenn-ops/Personal-News-Intelligence/commits/main/)。本轮晨报代码提交为 `f6c07e6661fdd3fe54433d7bef228eb0c19b629e`，上线前基线为 `e798982fea204b75422ae204fcf08b14f4f88920`。
- 晨报按研究方向均衡送评，最多两批各 32 篇，核验后按缺栏递补。保留原始论文标题与引用，以完整摘要编辑核心发现导读、研究目的、研究方法与结果、结论。晚报业务保持冻结。
- 发布验证包含 195 项 Python 测试及 9 项 Cloudflare Worker 测试。四组固定晚报输入的模型请求、筛选和 HTML 逐字节一致。用 12 月 1 日生产归档回放了候选分批、已保存文案核验及渲染。回放沿用保存的模型响应，现场检索和模型生成质量由后续自然刊期验证。
- 北京时间 2026 年 12 月 2 日至 12 月 8 日连续观察两刊。记录刊期、运行提交、推送状态、晨报覆盖与核验情况及晚报异常。观察期冻结主动优化，偶发问题先记录，期满复盘。12 月 1 日晨报无需补发。

## 故障与回滚

先核对 Cloudflare 日志、GitHub 作业、状态分支和 PushPlus 状态，再决定是否处置。存在 `accepted` 或 `submission_unknown` 时不得人工重发。代码回滚到已验证 SHA，状态分支不回滚；恢复从下一北京时间自然刊期开始。Cloudflare 失效时恢复上一已验证 Worker；只有获授权且确认刊期未占位后才使用当日补发入口。详细步骤见 [Cloudflare 调度说明](ops/cloudflare/README.md)。
