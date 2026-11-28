# AI 自动写番茄长篇：方向与模式调研（2026-11-28）

## 1. 近期开源项目（2026年9–11月新发布或大更新）
star、日期来自 GitHub API，2026-11-28 读取。

| 项目 | star | 首发 / 最近推送 | 核心机制 | 无人值守 | 免费 OpenAI 兼容端点 | 许可证 |
|---|---|---|---|---|---|---|
| zenstory-ai/oh-story-claudecode | 8981 | 2026-04-23 / 2026-11-28 | 14个技能：扫榜、拆文、细纲守卫（没细纲不准写）、状态卡+伏笔追踪落盘、story-deslop 脚本逐行扫AI腔 | 否，要宿主 Agent（Claude Code/Codex/OpenCode…）；可用 OpenCode 接免费端点 | 间接（经宿主） | MIT |
| LiPu-jpg/Openwrite (dsh-Openwrite) | ~1029 | 2026-11-27 仍活跃 | DeepSeek Harness 插件：56个小说工具，六域审稿 DAG，伏笔账本/正典，本地 FastEmbed 检索，多模型盲测 | 弱，以 dsh web 工作台为主 | 是（自填 Base URL/Key） | Apache-2.0 |
| EthanYoQ/Pagekin（原 AI-Novel-Writer） | 2947 | 2026-06-21 / 2026-11-28 | 设定→章节蓝图→写→审→修→定稿；批量最多连写10章 | 否（桌面端） | 是，也支持 Gemini 原生协议 | GPL-3.0 |
| ExplosiveCoderflome/ani-book-skill | 123 | 2026-07-16 / 2026-11-21 | Codex Skill：写法合同、人物声音约束、连续性提交、可恢复 | 否 | 间接 | Apache-2.0 |
| j77156057-art/ai-novel-generator | 0 | 2026-10-15 / 2026-11-24 | 混合 RAG + 知识图谱防漂移 + 有界前情 + 文体蒸馏 | 可（FastAPI 后端） | 未核实 | 未标 |
| EdenBush/J-Novel | 4 | 2026-08-30 / 2026-11-01 | 状态写进文件，“像不像人”做成退出码 | 部分 | 未核实 | 未标 |
| TianHengZhuang/Chinese-WebNovel-Master | 11 | v2.9.0 于 2026-10-21 | 规划/写/编辑多代理 + 留存打分 + 故事圣经 | 否（Skill） | 间接 | MIT |
| AceSpike/StarT-Novel | 4 | 2026-10-08 | 题材雷达→逐章写与自检→三审稿员 | 否（桌面端） | 是 | GPL-3.0 |
| nattiini45/caotang | 3 | 2026-10-14 / 2026-11-28 | 本地写作台，提案审批+检查点 | 否 | 是 | MIT |

已知项目的近况：
- InkOS：11483 star，最后推送 2026-10-24。正式版 v1.8.0 于 2026-08-17 发布，需要 Node 22，生产流程统一到 pi harness。v1.7.0 新增 `inkos auto` 和 revisionGate（strict/lenient/always）。9–11月没有新版本。
- ainovel-cli：2384 star。v0.7.10 于 2026-10-15 发布（修复问题、提速）。最后推送 2026-11-08。
- webnovel-writer：8096 star，最后推送 2026-11-19。主线已转到 DeepSeek Harness v8，Claude Code 版 v6 保留在另一分支。
- chinese-novelist-skill：5703 star，最后推送 2026-11-26。
- AI-Novel-Writing-Assistant：3579 star。v0.8.12 于 2026-11-22 发布（导演 V2 分阶段审稿、全书完稿检查）。
- sumeru：248 star，最后推送 2026-10-29。

这几个月的趋势：新项目大量围绕 DeepSeek Harness 和 Claude Code 的 Skill 生态，真正能在命令行无人值守跑完整本书的成熟引擎，仍然只有 InkOS 和 ainovel-cli 两个。

## 2. 平台政策
- 番茄：允许 AI 辅助，但发布时必须如实勾选“是否使用AI”（2025-09 起，对应《人工智能生成合成内容标识办法》第10条）。2026-05 明确四类严禁的低质创作：AI粗制滥造、格式混乱、结构失常、空洞水文。处置分级为拒签、减少分发、限制更新、下架7天/30天/永久。2026-09-07 起新增完本签约，并提高签约门槛，“AI粗制滥造”写进了不予签约的情形。处置量级：6月拒签10万余本、7月16万本、9月14万本。2025-11 起每个账号每天最多新建1部长篇、每月最多3部。审核主要靠机器判定，读者也能以“AI水文”举报。9月公告还专门点名“仓促收尾、结局残缺”。
- 阅文/起点：投稿页写明拒绝 AI 生成内容，查实后无法签约。

## 3. 免费模型额度（2026-11）
- Gemini：限额只在 AI Studio 里显示。按二手来源，Gemini 2.5 Pro 和 2.5 Flash 将在 2026-12-01 自动改路由到 3.8 Flash 和 3.5 Flash-Lite。Google 的 $300 试用金已不能用于 Gemini。
- Groq：Llama 3.3-70B 和 3.1-8B 已于 2026-08-16 对免费用户下线。现在的免费模型是 gpt-oss-120b、gpt-oss-20b、qwen3.8-27b，每个 30 RPM、1000 RPD、8K TPM、200K TPD。
- OpenRouter `:free`：20 RPM、50 RPD，失败的请求也计数（充 $10 后升到 1000 RPD，但这属于付费）。2026-11-23 时只有12个免费文本模型，有的已公布下线日期。

## 4. 结论（与对话中的汇报一致）
见对话中的汇报。
