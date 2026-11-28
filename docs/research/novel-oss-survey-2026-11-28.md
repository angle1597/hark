# 开源项目普查（第二轮）：免费模型 + GitHub Actions 无人值守写番茄男频长篇
2026-11-28 整理。star、最近推送日期（pushed_at）、许可证都来自 GitHub API，当天读取。功能描述来自各仓库 README，**没有逐个安装运行**。
上一轮看过的 15 个项目不再重复。Novelix（zxerai/novelix）是 InkOS 改名后的分支，命令几乎一样，也不另算。
原始数据：/workspace/work/survey/（uniq.tsv 是搜索结果，rd/ 是各仓库 README，*.md 是 awesome 清单全文）。

读过的 awesome 清单：ZanePoe/awesome_novel_writing（全文，44 个项目）、UnderleveledBuilder/awesome-novel-skills（全文，“去AI味”有 36 个、“发布”有 6 个）、Picrew/awesome-llm-story-generation（论文+代码）、finxter/awesome-ai-book-writing、yingpengma/Awesome-Story-Generation。

图例：无人值守 = 能不能在命令行里不靠图形界面一路跑完；兼容 = 能不能接 OpenAI 兼容的 base_url（也就是能接我们的 LiteLLM）。

## A. 整本书引擎（InkOS 的替代 / 参照）
| 项目 | star | 最近推送 | 核心机制 | 无人值守 | 兼容 | 许可 | 对我们的用处 |
|---|---|---|---|---|---|---|---|
| [Xiaoyangy/novel-studio](https://github.com/Xiaoyangy/novel-studio) | 167 | 2026-09-23 | Go CLI。先冻结全书章位，以弧为单位做角色 Agent 推演，生成不可变的“章节合同”，再逐章渲染、逐章审核；正文与状态绑 SHA-256；断点和租约保证可以幂等恢复 | **能**（`novel-studio --pipeline --new-novel`、`--dir` 续跑、`--check` 验证模型路由） | 能（按角色配 provider 和 fallback） | Apache-2.0 | 新发现里最像 InkOS 的无人值守引擎，可以当第二备选（与 ainovel-cli 并列）；它的“章节合同”和“通过审核才进正史”值得学 |
| [NousResearch/autonovel](https://github.com/NousResearch/autonovel) | 1704 | 2026-03-20 | 仿 autoresearch 的“改→评→留/弃”循环：地基分>7.5、每章>6.0 才留；对抗式“砍500字”编辑、读者团、Elo 对比章节 | 能（`run_pipeline.py --from-scratch`） | 否，绑定 Anthropic | **无许可证**（代码不能直接拿来用） | 只借思路：机械套话打分 + LLM 评委 + 平台期停止 |
| [MaoXiaoYuZ/Long-Novel-GPT](https://github.com/MaoXiaoYuZ/Long-Novel-GPT) | 1262 | 2025-11-05 | 大纲→章→正文逐层扩写 | 否（网页/Docker） | 能（GPT_BASE_URL） | 无 | 已停更，不推荐 |
| [YILING0013/AI_NovelGenerator](https://github.com/YILING0013/AI_NovelGenerator) | 6558 | 2026-11-05 | 雪花法从卷、弧、场景展开到章纲，管理角色/势力/伏笔状态；新版改成由作者审定候选稿 | 否（桌面启动器） | 能 | AGPL-3.0 | 老牌项目，现在偏人工协作，不适合 Actions |
| [xiamuceer-j/MuMuAINovel](https://github.com/xiamuceer-j/MuMuAINovel) | 3365 | 2026-11-13 | 网页工作台：拆书、提示词工坊、按分析结果重写 | 否（Docker 网页） | 能 | GPL-3.0 | 社区提示词可以参考 |
| [Nigh/show-me-the-story](https://github.com/Nigh/show-me-the-story) | 655 | 2026-11-10 | 不到 5MB 的单个 Go 程序加网页界面，按批规划章节、写、改、导出 | 否（网页驱动） | 能 | MIT | 轻量，但要人点 |
| [KazKozDev/NovelGenerator](https://github.com/KazKozDev/NovelGenerator) | 162 | 2026-11-24 | 因果规划、持久记忆、场景交接、连续性检查 | 部分（`scripts/run-book.ts`） | Gemini / Ollama | **BSL 1.1，不是开源许可** | 只能参考 |
| [XTmingyue/harnessNovel](https://github.com/XTmingyue/harnessNovel) | 208 | 2026-08-23 | 拆书+仿写：世界观→卷纲→章纲，各阶段可配不同模型，支持断点续写 | 部分（Python 脚本） | 能（每阶段单独 BASE_URL） | GPL-3.0 | “拆爆款再仿结构”的流程可参考 |
| [ydsgangge-ux/dramatica-flow](https://github.com/ydsgangge-ux/dramatica-flow) | 191 | 2026-11-20 | 按 Dramatica 理论做因果链；伏笔走“埋设→追踪→预警→回收”，超期提醒；角色关系强度 -100~+100；角色 5 章不出场就预警 | 否（网页） | 能（DeepSeek/Ollama/OpenAI 兼容） | MIT | 伏笔超期规则、角色掉线预警可以抄进我们的审计 |
| [mrigankad/NovelOS](https://github.com/mrigankad/NovelOS) | 62 | 2026-11-13 | 六种 Agent（含 Guardian），有确定性的连续性模块和 Autopilot | 部分 | 能（支持 Groq/OpenRouter/Gemini） | AGPL-3.0 | 参考 |
| [remacheybn408-boop/ProseForge](https://github.com/remacheybn408-boop/ProseForge) | 74 | 2026-10-22 | SQLite 记忆、21 道 Guard 门禁、Agent 陪审团、防幻觉 | 部分（Work 集群全自动） | 能 | AGPL-3.0 | 门禁清单可参考 |
| [GLFzr/QianBi-Novel](https://github.com/GLFzr/QianBi-Novel) | 51 | 2026-11-23 | 正则 “must 契约”注入每次写作提示词，写完再做确定性复检，违规就拦下；本地正则扫 AI 味 | 否 | 能（BYOK） | MIT | **“硬设定写成正则、写完机器复检”这个思路很便宜**，可以搬 |
| [Hurricane0698/novelwriter](https://github.com/Hurricane0698/novelwriter) | 313 | 2026-11-18 | 结构化世界模型，后台 worker 自动提取 | 否（Docker 网页） | 能 | MIT | 参考 |
| [iLearn-Lab/NovelClaw](https://github.com/iLearn-Lab/NovelClaw) | 375 | 2026-10-12 | 以动态记忆为核心的协作框架 | 否 | 能 | MIT | 参考 |
| [Doriandarko/gemini-writer](https://github.com/Doriandarko/gemini-writer) | 344 | 2025-12-24 | 单 Agent CLI 自主写书，上下文满了用摘要恢复 | 能 | 只接 Gemini | MIT + 商用署名条款 | 太简单，不如 InkOS |
| [zy-zmc/tianming-novel-ai-writer](https://github.com/zy-zmc/tianming-novel-ai-writer) | 460 | 2026-11-04 | 15 维事实快照、6 道门禁、每章状态回写 | 否 | 能 | 无 | 作者已删旧源码、转去新项目，不可用 |

## B. 研究代码（英文长篇）
| 项目 | star | 最近推送 | 机制 | 许可 | 用处 |
|---|---|---|---|---|---|
| [zhennan1/NstAgent](https://github.com/zhennan1/NstAgent) | 10 | 2026-10-20 | 先冻结大纲，再逐章做“叙事状态追踪”：状态 t 加本章 → 状态 t+1（人物、已发生事件、未来要求），写时可回查前文 | MIT | 跟 InkOS 的真相文件同一思路，有论文数据佐证 |
| [jindongli-Ai/ConWriter](https://github.com/jindongli-Ai/ConWriter) | 2 | 2026-10-28 | 静态记忆 + 动态记忆，用轻量神经符号规则约束状态转移（EMNLP Findings 2026） | MIT | 参考 |
| [facebookresearch/doc-storygen-v2](https://github.com/facebookresearch/doc-storygen-v2) / [yangkevin2 Re3](https://github.com/yangkevin2/emnlp22-re3-story-generation) / [DOME](https://github.com/Qianyue-Wang1/NAACL-25-DOME-story-generation) | 94 / 257 / 4 | 2026-05 / 2022 / 2026-03 | 分层大纲、细化后再写 | 混合 | 已经过时，只看思路 |

## C. 零件
### 去 AI 味 / 人类化（中文）
| 项目 | star | 最近推送 | 机制 | 无人值守 | 许可 | 接哪一环 |
|---|---|---|---|---|---|---|
| [ismilewolf-eng/sloptrim-zh](https://github.com/ismilewolf-eng/sloptrim-zh)（英文原版 [seyedehsanhadi/sloptrim](https://github.com/seyedehsanhadi/sloptrim)，436★） | 15 | 2026-10-18 | 85 条模式，`scripts/detect_zh.py` 给 0–100 分，按分档决定改多少；`--clean` 清理零宽字符等；只用 Python 标准库，不调用模型 | **能**（纯脚本） | Apache-2.0 | 体检：一道零 token 的确定性闸门 |
| [blankym/inkbone](https://github.com/blankym/inkbone) | 6 | 2026-11-24 | `npx inkbone audit/doctor`：280 字滑窗查 AIGC 结构、语域、套话、主语链、退化；活账本 ledger.json 防剧透、防死人复活；整书体检能测**跨章回声率**和全书套话 Top10；还提供 MCP | **能**（npx CLI） | MIT | 体检 + 每 10 章整书体检。很新（11-17 才建），要锁版本 |
| [KKKKhazix/human-writing](https://github.com/KKKKhazix/human-writing) | 4786 | 2026-11-15 | 活人感写作 skill，附 `scripts/check_prose.py` 查硬禁令（翻案腔、“在当今……时代”等） | 脚本可以 | MIT | 体检多一条硬规则 |
| [MrGeDiao/shuorenhua](https://github.com/MrGeDiao/shuorenhua) | 2826 | 2026-11-27 | 中文去套话改写，分自由/句内/原位三档改动范围，保事实；附 123 条评测集 | 提示词 | MIT | 定点改写的提示词 |
| [deedeekong07-alt/fiction-humanizer-zh](https://github.com/deedeekong07-alt/fiction-humanizer-zh) | 15 | 2026-06-01 | **专门针对小说**：修梗概感、情绪标签、对白汇报腔、冲突没代价；按“铺垫-过程-余波”重写；强化前 300 字和章末钩子；区分升级流、强情绪网文等题材 | 提示词 | MIT | 定点改写的提示词（最对口） |
| [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh) | 23960 | 2026-09-23 | 31 个检查点（含 6 项中文专项） | 提示词 | MIT | 通用，偏非虚构 |
| [Nanako0129/sepia](https://github.com/Nanako0129/sepia) | 3972 | 2026-11-25 | 先修叙事结构，再动措辞（依据 StoryScope 论文）；`check_persona.py` | 部分 | MIT | 以英文为主，思路可借 |
| [larashero3-dotcom/lieflat-less-ai-tone](https://github.com/larashero3-dotcom/lieflat-less-ai-tone) | 9101 | 2026-11-11 | 520 万字人机对照语料，只保留检验通过的 11 项特征；`detect.py`、`report.py` | 能 | **CC BY-NC 4.0，禁止商用** | 这本书要签约赚钱，**不要接**，只能读它的研究结论 |
| [swaylq/humanize-chinese](https://github.com/swaylq/humanize-chinese) | 31 | 2026-08-29 | 零 LLM 检测+改写；`detect_cn.py --scene novel` 专门用 Gemini 写的小说章节校准过 | 能 | **MIT Non-Commercial** | 同上，不接 |
| [conorbronsdon/avoid-ai-writing](https://github.com/conorbronsdon/avoid-ai-writing) | 6392 | 2026-11-24 | 只检测或原地改两种模式 | 提示词 | MIT | 英文，用处小 |
| [CHATS-lab/verbalized-sampling](https://github.com/CHATS-lab/verbalized-sampling) | 828 | 2026-11-08 | 让模型一次给出多个候选并标概率，再按分布抽样，多样性提高 2–3 倍 | 提示词方法 | Apache-2.0 | 写细纲时出爽点和钩子，避免千篇一律 |
| [sam-paech/antislop-sampler](https://github.com/sam-paech/antislop-sampler) / [auto-antislop](https://github.com/sam-paech/auto-antislop) | 360 / 213 | 2026-03 / 2026-07 | 采样阶段回溯禁词；微调去套话 | 要能拿到 logits 或本地模型 | Apache / 无 | 免费 API 用不了 |

### 一致性 / 伏笔 / 审计
| 项目 | star | 最近推送 | 机制 | 无人值守 | 兼容 | 许可 | 接哪一环 |
|---|---|---|---|---|---|---|---|
| [Picrew/ConStory-Bench](https://github.com/Picrew/ConStory-Bench)（ConStory-Checker） | 186 | 2026-04-07 | ACL 2026 论文配套。5 大类 19 小类一致性错误（人物、时间线、世界规则等），LLM 评委逐条给证据 | 能（`python -m constory.judge`） | 能（`--api-base`） | MIT | 每 10 章做一次跨章一致性审计；提示词是英文的，要汉化 |
| [siweina/dsh-novel-writer](https://github.com/siweina/dsh-novel-writer) | 32 | 2026-11-24 | 本地 bge-small-zh（WASM）零 API；六维文笔基线 μ±σ 防文风漂移；跨章查伏笔埋设跨度、人物连续缺席、大纲偏离；`novel_fix_plan` 排改稿待办 | 部分（stdio MCP 服务） | 不需要模型 | MIT | 文风漂移和伏笔跨度检查；要写个 MCP 调用壳 |
| [bbroot/novel-bug-checker](https://github.com/bbroot/novel-bug-checker) | 6 | 2026-11-18 | 逻辑漏洞、OOC、节奏、伏笔断裂，按四级出报告，每个问题给 3 种改法 | 提示词 | 经宿主 | 无 | 审计提示词参考 |

### 番茄题材 / 选题
| 项目 | star | 最近推送 | 机制 | 许可 | 用处 |
|---|---|---|---|---|---|
| [WindXRan/fanqie-radar](https://github.com/WindXRan/fanqie-radar) | 30 | 2026-09-07 | 番茄男频/女频阅读榜、新书榜快照（730+ 本），趋势差分，六维仿写适合度评分；纯标准库，带 MCP | MIT | 对照同类爆款的书名、简介、开篇节奏 |
| [lornshrimp/Lorn.NovelWriteSkills](https://github.com/lornshrimp/Lorn.NovelWriteSkills) / [LAY-lgtm/novel-writing-framework](https://github.com/LAY-lgtm/novel-writing-framework) | 262 / 280 | 2026-09 / 2026-05 | 网文写作资产库，番茄/起点平台适配方法论 | 无 / MIT | 提示词素材 |

### 免费模型路由（LiteLLM 之外）
| 项目 | star | 最近推送 | 机制 | 许可 | 评价 |
|---|---|---|---|---|---|
| [kaiser-data/free-llm-proxy-router](https://github.com/kaiser-data/free-llm-proxy-router) | 26 | 2026-11-27 | 单个 Go 程序。内置免费模型目录（Groq、AI Studio、Cerebras、OpenRouter、GitHub Models、Mistral、NVIDIA）；遇到 429 就让该模型冷却到厂商重置时间；404 自动跳过已下线的模型；每日用量重启后仍保留；全挂了返回 503 加 Retry-After，不编假答案 | MIT | 正好补 LiteLLM 的短板（不知道各家免费额度、不认识下线模型）。star 少，先在分支试 |
| [piyush-tyagi-13/llm-keypool](https://github.com/piyush-tyagi-13/llm-keypool) | 67 | 2026-05-05 | 多家 key 轮询、429 冷却，提供 OpenAI 兼容代理 | MIT | 备选 |
| [msmarkgu/RelayFreeLLM](https://github.com/msmarkgu/RelayFreeLLM) | 178 | 2026-11-27 | 免费档网关，自动故障转移 | MIT | 默认带一批不熟悉的小厂，谨慎 |
| [nejib1/Free-LLM](https://github.com/nejib1/Free-LLM) | 1160 | 2026-11-28 | 79 家免费提供商、460+ 模型的额度目录（free-llm.com） | MIT | 给每天 11:00 的“找新免费渠道”任务当数据源 |
| [QuantumNous/new-api](https://github.com/QuantumNous/new-api) | 52671 | 2026-11-27 | 完整的 AI 网关 | AGPL-3.0 | 对我们太重 |

### 自动发布到番茄（注意合规）
| 项目 | star | 最近推送 | 机制 | 许可 | 合规点 |
|---|---|---|---|---|---|
| [rockbenben/fanqie-publisher](https://github.com/rockbenben/fanqie-publisher) | 42 | 2026-11-09 | Playwright；按“起始日、每天几章、几点”排期；每章发完回平台核对，列出漏发的章 | MIT | 有“稿件使用了AI创作”勾选项，**要勾上**。需要本机浏览器登录，不适合放 Actions |
| [hchcx/fanqie_auto_publish](https://github.com/hchcx/fanqie_auto_publish) | 251 | 2026-04-28 | 无人值守发文，断点续检 | 无 | 会自动勾选“使用AI”；但也会自动点掉“内容风险拦截”弹窗，**有违规风险** |
| [amm10090/fanqie-publisher-skill](https://github.com/amm10090/fanqie-publisher-skill) | 24 | 2026-10-25 | 回读正文逐字比对；真正提交要加 `--confirm-publish` | MIT | **默认把“是否使用AI”设成“否”**，我们用的话必须改 |
| [Kirby980/auto-fanqie](https://github.com/Kirby980/auto-fanqie) | 11 | 2026-05-14 | playwright-cli，有头浏览器加持久登录 | 无 | 参考 |

### 选模型用的评测
- [lechmazur/writing](https://github.com/lechmazur/writing)（479★，2026-11-17）：67 个模型的短篇创作对比排名。
- [EQ-bench/longform-writing-bench](https://github.com/EQ-bench/longform-writing-bench)（49★）：长篇规划、修订、8 章中篇。
- [OedonLestrange42/WebNovelBench](https://github.com/OedonLestrange42/webnovelbench)（16★，EACL Findings 2026）：中文网文评测。

用途：挑免费写手模型、评委模型时看排名，不用自己跑。

## D. 最值得接进现有 InkOS + LiteLLM 方案的 Top 5
现有流程：engine/chapter_loop.sh 逐章执行 `inkos write next` → `work/check_chapter.sh` 体检 → `engine/spot_fix.py` 定点修改（最多 2 轮）→ 还不过就进待精修。

1. **sloptrim-zh 的 detect_zh.py → 接进 check_chapter.sh 体检**（Apache-2.0，纯标准库，零 token）
   给每章一个 0–100 的 AI 味分，和现有去味指数一起判。分数高才调用 spot_fix，同时把命中的模式和行号交给 spot_fix 当修改清单。KKKKhazix/human-writing 的 check_prose.py（MIT）可以一并接进来，查硬禁令。
   预期收益：体检更稳定可复现，少调一次 LLM；spot_fix 拿到的是具体句子，改得更准。
2. **inkbone audit/doctor → 接进体检，外加每 10 章一次整书体检**（MIT）
   单章查 280 字滑窗结构、主语链、退化重复。整书测跨章回声率和全书套话 Top10。免费模型连写 150 章最容易出现“每章开头和收尾一个样、同一个比喻反复用”，正好能抓到。ledger.json 防死人复活，可以和 InkOS 的真相文件互相对照。
   风险：项目很新、star 少，要锁定 npm 版本，先在 engine-trial 分支试。
3. **ConStory-Checker → 每 10 章做一次跨章一致性审计**（MIT，接 LiteLLM 的 `--api-base`）
   用 Groq gpt-oss-120b 当评委，按 19 类一致性错误逐条给证据。查出的问题写进下 10 章的 context-file，或者交给 `inkos write rewrite`。提示词要汉化；每次只喂相关章节片段和真相文件，控制 TPM。
   预期收益：补上 InkOS 单章审计看不到的跨章矛盾（人设、时间线、世界规则），这是番茄“结构失常”“前后矛盾”被举报的主要来源。
4. **fiction-humanizer-zh（加 shuorenhua 的“原位”档）→ 换进 spot_fix.py 的改写提示词**（都是 MIT）
   现在的定点修改是通用去味。fiction-humanizer-zh 专修网文常见毛病：梗概感、情绪标签、对白汇报腔、冲突没代价，还会强化前 300 字和章末钩子。shuorenhua 的“原位改”只动问题句，保事实、保口癖，和“只改不过段落”的策略一致。
   预期收益：去味指数从 85 往 90 以上推，又不推倒重写。这部分只改提示词，零依赖。
5. **free-llm-proxy-router → 挂在 LiteLLM 后面当兜底，或在分支替换 LiteLLM 试跑**（MIT）
   它知道各家免费档额度，429 后冷却到厂商重置时间，404 自动跳过下线模型，用量重启后不丢。正好解决“Groq Llama 下线、Gemini 12-01 改路由、OpenRouter 失败也计数”这类问题。它还支持 Cerebras、GitHub Models、Mistral 免费档，可以加日额度（**注册新平台要先问用户**）。nejib1/Free-LLM 目录可以给每天找免费渠道的任务当数据源。
   风险：star 少；和 LiteLLM 两层代理会多一层排障。

到发布阶段再接：rockbenben/fanqie-publisher（MIT，排期发布加逐章核对，**必须勾“使用AI”**，在本机跑，不放 Actions）。
引擎备选：Xiaoyangy/novel-studio（Apache-2.0，Go CLI，能无人值守，有断点恢复），可以和 ainovel-cli 一起列为 InkOS 卡住时的第二方案。

## E. 不要用 / 要小心
- 许可证不允许商用：lieflat-less-ai-tone（CC BY-NC）、humanize-chinese（MIT Non-Commercial）、NovelGenerator（BSL）。无许可证的项目（autonovel、Long-Novel-GPT、hchcx 等）代码不能直接复制。
- amm10090 发布工具默认申报“未使用AI”；hchcx 会自动点掉内容风险弹窗。这两个都和番茄 AI 申报规定冲突。
- “免费无限 Gemini/Claude”一类的网页逆向代理（gemini-web-proxy、puter-pool、AIClient2API 等）违反服务条款，有封号风险，已排除。
