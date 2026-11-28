# 免短信、免绑卡的免费大模型渠道 + 近两周 AI 写网文新消息（2026-11-28）

> 约束：只免费、不绑卡、不实名、不付费、**不需要手机短信**。仅用 web_search/web_fetch 查文档与第三方追踪站，**未注册、未实测**。限额以各家控制台为准。
> 与已有调研的关系：/workspace/work 下 novel-oss-survey、fanqie-ai-research、novel-direction-research、zhichu-research 都没覆盖“免费模型渠道”，本文不重复。

---

## 0. 结论先行：推荐 3 家

| 排名 | 渠道 | 用途 | 注册方式 | 免费额度 | 为什么 |
|---|---|---|---|---|---|
| ★1 | **现有 Gemini key 里的 Gemma 4 31B / 26B**（Google AI Studio 免费档） | 主力备用写手 + 大批量审稿 | **不用新注册**，同一个 Gemini key | Gemma 4 31B / 26B：**30 RPM、14,400 RPD**；Gemini 4 Hydrogen 只有 5 RPM / **20 RPD**；Gemini 3.5 / 3.1 Flash-Lite 约 500 RPD | 零新增账号；日额度比 Hydrogen 大 700 倍，Hydrogen 只留给关键章或终审 |
| ★2 | **Z.ai（智谱国际站）GLM-4.7-Flash** | 中文写作备用 / 第二评委 | 邮箱+密码，或 Google / GitHub 登录；**国际站基础注册不要手机**；不绑卡 | GLM-4.7-Flash、GLM-4.5-Flash、GLM-4.6V-Flash 输入、输出、缓存**全部 $0**，长期有效；200K 上下文；官方不公布限速（第三方实测约 1 并发） | 中文原生模型，写网文语感比 gpt-oss 自然；OpenAI 兼容；服务条款允许商用（只禁止拿它训练竞品模型） |
| ★3 | **Cloudflare Workers AI** | 评委 / 审稿 / 兜底 | Cloudflare 账号（邮箱注册），Workers Free 计划**不绑卡** | 每天 **10,000 Neurons**，00:00 UTC 重置；文本生成 300 RPM | OpenAI 兼容；一个账号能调 glm-4.7-flash、gpt-oss-120b、qwen3.8-27b、gemma-4-26b 多个模型，适合评委轮换 |

**分工建议**：Gemini Hydrogen 写关键章或终审（每天 20 次）→ Gemma 4 31B 写日常章节和自查 → GLM-4.7-Flash（Z.ai）做中文润色和第二评委 → Cloudflare 跑 gpt-oss-120b / glm-4.7-flash 做第三评委和兜底。Groq gpt-oss-120b 继续审稿，前提是 403 问题解决。

---

## 1. 逐家明细

### 1.1 GitHub Models ——❌ 已关停，不能用
- 2026-06-16 停止接受新用户，**2026-07-30 全面关停**：playground、模型目录、推理 API 和 BYOK 全部下线，对老用户也一样。官方页：https://docs.github.com/en/github-models （“As of July 30, 2026, GitHub Models has been fully retired”）。
- 在 Actions 里给 `GITHUB_TOKEN` 加 `models: read` 的老做法已经失效；`actions/ai-inference` v3（2026-07-29）改为只能调 GitHub Copilot CLI，权限换成 `copilot-requests: write`，消耗 Copilot 的 AI 额度。来源：https://www.issoh.co.jp/tech/details/6873/ 。Copilot 免费额度能否用来写小说，本次未核实。
- 结论：**angle1597 这个 GitHub 账号不能提供免费推理**。

### 1.2 Cloudflare Workers AI ——✅ 推荐（评委 / 兜底）
- 注册：邮箱注册 Cloudflare 账号，留在 Workers Free 计划，不绑卡。需要准备 **Account ID** 和一个带 Workers AI 权限的 **API Token**。
- 额度：每天 10,000 Neurons（Free 和 Paid 计划都送），00:00 UTC 重置，用完直接报错，**不会扣钱**。官方：https://developers.cloudflare.com/workers-ai/platform/pricing （页面更新于 2026-11-18）。
- OpenAI 兼容地址：`https://api.cloudflare.com/client/v4/accounts/$ACCOUNT_ID/ai/v1`（chat/completions）。官方：https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility
- 免费账号**不能调**的模型：kimi-k2.6 / k2.7-code、glm-5.2 / 5.3 / 5.3-flash、deepseek-v4-flash / v4.1-flash / v4-pro、inkling-2-small（官方注明需要付费计划）。
- 免费账号能调的模型和单价（Neurons / 百万 token），以及按**每章输入 8K、输出 4K token** 估算的每日章数（未计算思考 token，实际会更少）：

| 模型 | 输入 | 输出 | 约多少 Neurons/章 | 约多少章/天 | 中文写作 |
|---|---|---|---|---|---|
| `@cf/zai-org/glm-4.7-flash` | 5,500 | 36,400 | ~190 | ~50 | 好（中文原生） |
| `@cf/google/gemma-4-26b-a4b-it` | 9,091 | 27,273 | ~180 | ~55 | 中上 |
| `@cf/openai/gpt-oss-120b` | 31,818 | 68,182 | ~530 | ~19 | 中（适合当评委） |
| `@cf/qwen/qwen3.8-27b` | 40,909 | 290,909 | ~1,490 | ~6 | 好，但很贵 |

- 风险：模型 ID 会被下线换名（例如 2026-11-27 llama-3.1-8b-instruct 被下线），代码里要写好兜底。来源：https://llms.free/apis/cloudflare-workers-ai

### 1.3 Z.ai GLM Flash（智谱国际站）——✅ 推荐（中文写作备用）
- 注册：z.ai 支持邮箱 / Google / GitHub 注册，**国际站基础注册不要手机验证**（https://aicredits.dev/submissions/198-z-ai-glm-4-5-flash-glm-4-7-flash-and-glm-4-6v-flash-100-free-via-api ；https://freellmapihub.com/collections/no-phone 标注 no card / no phone，2026-11-19）。一篇文章说注册时也可选手机号（https://cheapaimodel.ai/blog/glm-api-international ），那只是可选项，选邮箱就行。
- 免费模型：GLM-4.7-Flash（200K 上下文）、GLM-4.5-Flash、GLM-4.6V-Flash，四列价格全部标 Free。官方价格页：https://docs.z.ai/guides/overview/pricing 。注意 **GLM-5.3-Flash 收费**（$0.15 / $0.50），别选错。
- 限速：官方不公布，登录后在 z.ai/manage-apikey/rate-limits 查看；第三方实测约 1 个并发、每秒 1 次左右（https://toolfreebie.com/glm-free-api ）。超限返回 429（错误码 1302），要做退避重试。
- 接口：OpenAI 兼容 `https://api.z.ai/api/paas/v4`，也有 Anthropic 兼容接口。
- 数据：官方称 API 数据默认不用于训练。
- 国内站 bigmodel.cn 注册要手机号 + 实名，**不要用国内站**。

### 1.4 Gemini API 免费档（已有 key）——✅ 加用 Gemma 4
- Gemini 4 系列里只有 **Hydrogen（gemini-4-hydrogen）** 有免费档，Carbon / Neon / Argon 需要付费。官方：https://aistudio.google.com/docs/whats-new-gemini-4-hydrogen
- 免费限额（多篇实测一致，2026-11-13～21）：Hydrogen 5 RPM / 250K TPM / **20 RPD**；**Gemma 4 31B、Gemma 4 26B：30 RPM / 14,400 RPD**；Gemini 3.5 / 3.1 Flash-Lite 约 500 RPD。限额按 project 计算，同一个 project 多建几个 key 不增加额度；太平洋时间 0 点重置（北京时间 16:00 或 17:00，看是否夏令时）。来源：https://www.aiblogly.com/how-to-get-gemini-api-key-for-free ；https://zenn.dev/mckosei/articles/202611-gemini-4-hydrogen-free-tier
- 注意：免费档的数据会被 Google 用于改进产品；Gemma 的模型 ID 用 ListModels 接口确认后再写进配置。

### 1.5 OVHcloud AI Endpoints ——⚠️ 应急备用（完全不用注册）
- **不要账号、不要 key**，匿名调用：每个 IP、每个模型 2 RPM。超限返回 429。OpenAI 兼容地址 `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1`。官方：https://docs.ovhcloud.com/en/guides/public-cloud/ai-machine-learning/ai-endpoints-getting-started （2026-11-19）。
- 存在分歧：有的站说匿名能调目录里所有模型（DeepSeek-V4.1-Flash、Qwen3.8-27B、gpt-oss-120b、Llama 3.3 70B 等），https://www.aiblogly.com/how-to-use-free-ai-api-without-api-key 在 2026-10-27 实测可用；另一份数据集说匿名免费的只有 Olala 等小模型（https://freellmapihub.com/collections/no-phone ）。**要先测一次才能确认**。
- GitHub Actions 的 runner IP 每次都变，2 RPM 可以当兜底用，但不能当主力。

### 1.6 Cohere ——⚠️ 能注册，但不适合商用
- 邮箱 / Google / GitHub 注册，不要手机、不绑卡，注册后自动生成 Trial key。
- 额度：每月 1,000 次调用，chat 20 RPM；模型有 command-a-plus、command-a、command-a-reasoning 等，官方说优化过简体中文。
- OpenAI 兼容：`https://api.cohere.ai/compatibility/v1`
- **致命问题**：Trial key 按条款**不能用于生产或商业用途**（https://cohere.com/pricing ），而这本书要签约赚稿费。最多拿来偶尔当评委，不进主流程。另外 Cohere 不对中国大陆开放（https://mvalentsev.github.io/awesome-free-ai-coding/providers/cohere ），只能在 Actions 里调。

### 1.7 SambaNova ——⚠️ 说法矛盾，不推荐依赖
- 文档写着：没绑支付方式的账号自动进免费档，gpt-oss-120b 和 gemma-4-31B-it 各 20 RPM、**20 RPD**、200K TPD。来源：https://docs.sambanova.ai/docs/en/models/rate-limits
- 但 Plans 页写“Add a payment method and purchase credits to run your first requests”（https://cloud.sambanova.ai/plans ），另有测试者遇到 402 PAYMENT_METHOD_REQUIRED（https://toolfreebie.com/sambanova-cloud-free-api ）。
- 就算能用，每天也只有 20 次，价值很低。

### 1.8 已排除的渠道（有硬门槛）
| 渠道 | 卡在哪 | 来源 |
|---|---|---|
| Cerebras | 2026-09 起必须先绑支付方式才给一次性 $5、30 天有效的额度 | https://www.cerebras.ai/pricing ；https://inference-docs.cerebras.ai/support/rate-limits |
| Mistral La Plateforme | 免费模式只包含 Vibe 和 Studio，**不含 API**；建 key 要开通计费（以前的 Experiment 计划还要手机验证） | https://docs.mistral.ai/admin/billing-usage/usage-limits |
| Hugging Face Inference Providers | 2026-10-07 起免费用户**不再送月度额度**，要买额度或开 PRO | https://huggingface.co/docs/inference-providers/en/pricing ；https://github.com/huggingface/hub-docs/pull/2865 |
| 硅基流动 SiliconFlow | 免费模型要先**实名认证**（支付宝刷脸）；注册用手机或邮箱；免费模型只有 9B 以下的小模型（GLM-4-9B、Qwen3-8B 等） | https://api-docs.siliconflow.cn/docs/userguide/faqs/authentication ；https://www.biegao.ai/siliconflow-free-models-how-to-use-api-key-quota-check/ |
| 魔搭 ModelScope | 必须绑定**已实名的阿里云账号**；额度从“每天 2000 次”改成按魔粒计算（每天登录送 200 + 绑阿里云送 50，24 小时有效） | https://www.modelscope.cn/docs/model-service/API-Inference/limits.md |
| NVIDIA NIM | 要手机验证（已经放弃） | — |
| Kimi / DeepSeek 官方 API | Kimi 要大陆手机 + 实名；DeepSeek 要先充值 | https://freellmapi.link/llms-full.txt |

### 1.9 关于现有渠道的补充
- **Groq**：免费计划下 gpt-oss-120b 是 30 RPM / 1K RPD / 8K TPM / 200K TPD。新注册要手机验证，你已经有 key，不受影响。403 问题未查；可能是 Groq 前面的 Cloudflare 拦了 Actions 的 IP，建议在 workflow 里加一次探测并记录响应头。来源：https://freellmapihub.com/guides/free-llm-api-without-credit-card
- **OpenRouter**：`:free` 模型 20 RPM、**50 RPD**（累计充值满 10 credits 后升到 1,000 RPD，但那要付费）。来源：https://github.com/cheahjs/free-llm-api-resources （检索摘录）。
- 另有两个**限时**免费：LongCat 2.5 在 OpenCode 上每天 100 次（11-09 起，为期两周）；Kilo AI Gateway 匿名每个 IP 每小时 200 次。都不稳定，不建议接入。来源：https://freeai.alexai.top/ ；https://www.aiblogly.com/how-to-use-free-ai-api-without-api-key

---

## 2. 近两周（11-14 ～ 11-28）AI 写网文新消息

### 平台规则
1. **番茄：完本签约作品改为“平台逐章发布”**（11-18 发公告，11-19 0:00 生效）。签约后由平台陆续放出章节，作者后台显示“连载中”，正文仍然锁定不能改。影响：完本书也能拿到章节级别的读者数据，但只能用来指导下一本。https://pre.feelfish.com/zh/resources/news/2026-11-21 ；公告列表 https://writer.muyewx.com/writer/zone/notice?enter_from=pc
2. **番茄作家等级 3.0 过渡期结束**，11-12～14 批量调整等级，有作者从 Lv4 掉到 Lv2。连续更新、首次发书等加分取消，稿费分只看单本近 12 个月的最高值。https://www.toutiao.com/article/7707958639859958326/
3. **番茄 10 月低质治理公告**（11-18 发布）；“完本签约模式福利指南”（11-21）。同一个公告列表页。
4. **番茄“万象新章”计划**（11-13 上线，11-20 发官方文，活动到 12-12）：从短剧、漫剧的题材库选题扩写长篇。签约优先级：IP 改编潜力 > 创新度 > 可读性 > 同人。https://fanqienovel.com/writer/zone/article/7707236305431707710 ；https://www.sohu.com/a/1107072873_121124744
5. 舆论：起点和 QQ 阅读在 10-30 发公告，签约作品滥用 AI 的取消福利；11-20 果壳文章《抵制AI，断更一天》获 4.3 万赞，网文圈反 AI 情绪在升温。https://www.36kr.com/p/4077816535667592

### 新模型
6. **Gemini 4 Hydrogen**（11-12）和 **Neon**（11-18）发布。四款 Gemini 4 里只有 Argon 被官方提到创意写作，**免费档只有 Hydrogen**。马良写作 11-19 用 Hydrogen high 档写 5 种题材各 5 章：器物和动作细节扎实，模板化表达评分均值 2.5；内心算计写得偏密，18/25 章以台词收尾，有一次没按要求停在第 5 章，一口气写到第 10 章。https://maliangwriter.com/blog/gemini-4-hydrogen-web-novel-test/ ；Neon 实测：https://maliangwriter.com/blog/gemini-4-neon-web-novel-test/
7. 创意写作榜（11-22～26）：EQ-Bench Creative Writing v3 前几名是 GPT-6 Astra 2177、Kimi K3.1 Pro 2173、Claude Fable 5.1；LMArena 创意写作榜第一是 Claude Fable 5.2，Gemini 4 Argon、Carbon 紧随。都是付费模型，只作参考。https://whichmodelhq.com/guides/best-model-for-writing ；https://arena.ai/leaderboard/chat/text/creative-writing
8. **Hemmingway-1** 写作专用开源模型（11-28 报道）：许可证说法矛盾，可能**禁止商用**。https://ainews.leverageai.com.au/case/hemmingway-1-writing-specialist
9. **POLARIS-9B**（EMNLP 2026）：在 Qwen3.5-9B 上训练长故事写作，盲评与 Qwen3.5-27B 持平。https://aclanthology.org/2026.emnlp-main.627

### 开源项目
10. **everytime-novel v1.5.0**（11-27，MIT 许可）：先规划、后动笔，长篇分设定 / 大纲 / 卷纲 / 细纲四层，细纲没交齐不许写正文；每批正文过 20 维稽核；50 多个禁用词零容忍；去 AI 味脚本可以单独跑；作者用它写完 495 章。**和我们的流水线最对口，建议拿来抄稽核规则**。https://www.jxxy.net/ai/articles/A-GH-20261127-94263-everytime-novel-ai-long-form-novel-writing-system-plan-first-20-dimension-audit/
11. **青幕 AI 写作 CE（QMAI-CE）**（11-26，GPL-3.0）：社区接手闭源前的最后版本继续开源，面向百万字连载；本地全文检索并带出处，修订旧章时只检索当前章之前的定稿。https://www.80aj.com/2026/11/26/ai-writing-agent-claude/
12. **AI-Novel-Writing-Assistant v0.8.10～0.8.12**（11-20～22）：新增全书完稿检查（逐章检查衔接）。https://github.com/ExplosiveCoderflome/AI-Novel-Writing-Assistant/releases
13. **chinese-novelist-skill**（11-18～21 在 X 上传播，约 3.4K 星）：生成 10–50 章，每章 3000–5000 字，不达标自动返工，最多 3 轮。https://github.com/PenglongHuang/chinese-novelist-skill
14. **DSH-Creator 2.6.0**（11-17，MIT）：DeepSeek Harness 插件，作品工程目录加一套确定性检查工具。https://blog.yeyupiaoling.cn/article/1794877419146
15. 基础设施：**Hugging Face 推理改走 OpenRouter 的路由**（11-16），对免费用户没有新增额度。https://huggingface.co/blog/openrouter

---

## 3. 下一步建议（都不花钱）
1. 在 LiteLLM 配置里加 `gemini/gemma-4-31b-it`（ID 先用 ListModels 确认），用现有 key 跑一章，对比 Hydrogen 的质量。
2. 用户用**邮箱**注册 z.ai，拿 key，放进 GitHub Secrets（`ZAI_API_KEY`），LiteLLM 加 `openai/glm-4.7-flash`，api_base 填 `https://api.z.ai/api/paas/v4`。
3. 用户用邮箱注册 Cloudflare，建一个 Workers AI 权限的 token，Secrets 里放 `CF_ACCOUNT_ID` 和 `CF_API_TOKEN`；评委用 `@cf/openai/gpt-oss-120b`，兜底用 `@cf/zai-org/glm-4.7-flash`。
4. workflow 里加一个探测 job：依次请求 Groq、OpenRouter、OVH 匿名接口，记录状态码，确认 Groq 403 和 OVH 匿名能调哪些模型。

_未完成 / 不确定：OVH 匿名可调用的模型范围、SambaNova 免费档是否仍然有效、Z.ai 免费模型的真实限速，都需要实测。Cloudflare 每日章数是按单价估算的，不是实测。_
