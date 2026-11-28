# 直出质量专项调研（第四轮）：让免费模型写的番茄章节不用人工精修就能发
2026-11-28 整理。对象书：《全民空岛：打赏越多，死得越快》（规则怪谈 + 全民求生，50 万字，兼顾短剧改编）。
方法：只用 web_search、web_fetch、GitHub/HF 公开 API 读 README 和模型卡；没有安装或运行任何项目。
可信度标注：【已核】= 打开原页核对过；【摘录】= 只看到搜索摘要；【自报】= 作者或厂商自己公布的测试，没有第三方复现；【未核】= 推断或二手信息。
前三轮已覆盖、本文不再重复的：InkOS/ainovel-cli/novel-studio 等整书引擎，sloptrim-zh、inkbone、ConStory-Checker、fiction-humanizer-zh、shuorenhua、free-llm-proxy-router、番茄规则与收益、黄金三章与爽点密度规则（见 novel-oss-survey / fanqie-ai-research / novel-direction-research 三份报告）。

---

## 0. 三个改变判断的新发现

1. **Gemini 4 Hydrogen 在 Gemini API 免费档里，而且是目前同条件实测里模板腔最低的免费模型。**
   - 官方定价页：Gemini 4 Hydrogen 的 Free Tier 输入、输出都标 "Free of charge"。Carbon、Argon、Neon 不在免费档。【已核 https://ai.google.dev/gemini-api/docs/pricing 】
   - 马良写作做过同条件实测：5 个题材各写 5 章，人工不改。模板化表达评分（0–100，越低越好）Gemini 3.8 Flash 平均 19.6、单章最高 35；Hydrogen（high 档）平均 2.5。【已核，但属于厂商自测 https://maliangwriter.com/blog/gemini-4-hydrogen-web-novel-test/ 、 https://maliangwriter.com/blog/same-prompt-six-models-web-novel-test/ 】
   - 我们现在的写手 Gemini 3.x Flash，恰好是这组测试里模板词最重的一个。
2. **大模型评委偏爱 AI 文风，“多写几版让 AI 评委挑”可能越挑越像 AI。** 马良 10-03 的测试里，GPT 盲评时写手稿对真人原文 29/30 胜，同时把 29/30 篇真人原文判成 AI。【已核，自报，同上 Hydrogen 文】Pv233/AI_novel 实测 gpt-4o-mini 在两两对比中位置偏差 76.5%，只按一个顺序比的结果不可信。【摘录 https://github.com/Pv233/AI_novel 】所以择优必须**先过确定性指标**，LLM 评委排在后面，而且正反两个顺序各比一次。
3. **出现了专门挑中文网文“八股句”的开源小模型 JEVnovel 3（0.8B，Apache-2.0）。** 它逐句打分，并指出这句话从哪一片开始写差、该删还是该改。【已核 https://huggingface.co/aikexue170/jev-novel-3-0.8b-bf16 】这正好补上 sloptrim 只会查词表的短板，而且不花 API 调用。

---

## 1. 让 AI 网文达到直出水平的具体方法（只列能落地的）

| 方法 | 做法要点 | 可用实现 / 教程 | 许可 | 证据强度 | 对我们 |
|---|---|---|---|---|---|
| **场景卡 → 剧本 → 正文**（先定约束再写） | 场景卡逐人列出“本场知道什么 / 想要什么”、3–5 个必须发生的事件、结束时至少两项状态变化、禁写项、开场画面和收尾画面，最后附 200 字“读懂校验”。对白多的场次再加一张“对白-动作编排表”：情绪值连续 3 行同向就打断，信息增量为 0 的行删掉，标出 2–3 处要放慢写的地方。前两步不出正文。 | 百度云文章《开源小说写作工作流 Lite v0.2》，附可直接复制的三段提示词 https://cloud.baidu.com/article/9848156 | 文章未写仓库地址和许可（**未核**） | 作者自报：只改正文环节，AI 率从 79% 降到 <1%（检测工具未说明）【自报】 | **直接用**：InkOS 每章写之前加一步场景卡，作为 context 注入；“读懂校验”可以机器比对真相文件 |
| 双层大纲（剧情思路卡 + 叙述式场景纲要），大纲本身也查 AI 味 | 先定起点状态和终点目标，再写因果链 | [wwt87/vibe-noveling](https://github.com/wwt87/vibe-noveling)（README 写明“针对 GLM-5/5.1 深度定制”，要关掉思考模式）；内置 `booming`（10 套掀桌走向）、`fuck-it`（同一终点的单章加戏，3 套） | 上游 TulanCN 版为 MIT【摘录】 | 无量化数据 | 借 `fuck-it` 的做法：终点不变，只把单章写得更炸，适合加强规则怪谈的“反转” |
| **文风锚定 / 风格圣经** | 从样本算出统计指纹（句长分布、段长、对话占比、标点节奏），每章注入约 300 token；写完对比，**句长偏差 >30% 或对话占比偏差 >15 个百分点就重写** | InkOS 自带 `inkos style analyze/import`，产出 style_profile.json 和 style_guide.md【摘录 https://github.com/fighthorse/inkos 】；门控阈值来自 [tyxben/AI_novel](https://github.com/tyxben/AI_novel) 的 spec 提交 e0fee23【摘录】；[woanderingboy/novel-writing-pipeline](https://github.com/woanderingboy/novel-writing-pipeline) 的 `fingerprint_extract.py` 只输出统计，不落原文（MIT，2★） | MIT | 无量化数据 | **直接用**：InkOS 已有这个功能，只差把阈值做成硬门禁 |
| few-shot 优秀片段 | 注入 800–1200 字“作者自己写的”样本，对齐句长和用词（Lite v0.2 第三段提示词）。dsh-novel-craft 换了个思路：读候选稿时点赞点踩，让模型总结成约 700 字节的“已验证偏好 / 避免写法”档案，档案里不放原文 | https://dsh.lewz.cn/shiyan688-dsh-novel-craft （MIT，跑在 DeepSeek Harness 上）【摘录】 | MIT | 无量化 | 版权：**别把别人的番茄原文塞进提示词**。few-shot 用我们自己已经验收的章节；对标书只取统计指纹 |
| **多候选 + 择优（best-of-n）** | 生成 N 版，由评分器选一版。研究：StoryAlign 训练的 8B 故事奖励模型做 best-of-16，胜率 63–75%【摘录 https://arxiv.org/abs/2605.04831 】；APT 按维度做两两淘汰赛，在开放任务上提升最大【摘录 https://arxiv.org/html/2611.08640v1 】 | 网文场景的现成实现：PlotPilot 读者模拟（下一行）；Pv233/AI_novel 的 `quality_ab_debias.py`（正反顺序去偏）【摘录】 | Pv233：未核 | 网文场景没有公开的 A/B 数据 | **小心用**：见 0.2，评委偏爱 AI 腔。Hydrogen 会忽略 temperature（马良文转述 Vertex 文档，AI Studio 端**未核**），多样性要靠换切入方式，不能靠升温 |
| **读者模拟评审 / 追读预测** | 三类读者（老书虫 / 路人 / 挑刺党）× 四维（悬疑保持、爽感、劝退风险、情感共鸣）+ 钩子强度 | [shenminglinyi/PlotPilot](https://github.com/shenminglinyi/PlotPilot) PR #135（已合并）。1490★，2026-11-23 仍在推送，**许可证 "Other"，要先读条款** | 未定 | 无量化 | 照这个思路自己写一份评审提示词（不复制代码），只给关键章用 |
| 追读诊断六维 | 钩子 / 爽点 / 伏笔 / 人设 / 节奏 / 人味，按读者留存视角给分 | [tance-mang/chinese-webnovel-skills](https://github.com/tance-mang/chinese-webnovel-skills) `/webnovel:review`、`/webnovel:annotate`（标钩子、爽点、高潮，出节奏数据表）。173★，MIT，2026-11-08 推送 | MIT | 无量化 | 提示词可直接借，用在验收的人读项上 |
| **分层修订（结构 → 场景 → 句子）** | 先做全局审查，再到场景级，最后协调修改，避免改一句破坏全局 | Dramaturge 论文 https://arxiv.org/abs/2510.05188 （代码**未找到**）；Nanako0129/sepia（上一轮已列）；tyxben/Pv233 的 7 维仪表盘中，“伏笔兑现率 ≥60%”设为硬门禁 | — | 论文有数据（英文剧本） | 把我们的顺序固定下来：结构审计 → 场景卡复核 → JEV/sloptrim 句级修。**不要先去味再改结构** |
| 事件冷却 + 切入模式轮换 | 冲突、羁绊、经营、风土、危机五类事件各有冷却期；8 种叙事切入方式按章号取模轮换；非终局章不准解决主线冲突，每章至少新增一个未解问题 | [BillChen-29/novel-base](https://github.com/BillChen-29/novel-base)【摘录，许可未核】 | 未核 | 无量化 | **零成本**，写进细纲规则。专治 Hydrogen“连续多章亮底牌 + 反问收尾”的毛病 |
| 研究方向（暂无可用代码） | ReaderScope（模拟读者反应轨迹，生成时控制，EMNLP 2026）；ChapterRL（用读者续读数据设计奖励）；Steering Readerly Dynamics（小模型预测读者反应轨迹）；NstAgent（上一轮已列） | https://aclanthology.org/2026.emnlp-main.1074.pdf 、 https://aclanthology.org/2026.findings-emnlp.907.pdf 、 https://arxiv.org/abs/2611.00469v1 | — | 论文 | 只借思路，没有现成可接的代码【未核代码】 |

---

## 2. 免费模型里谁的中文网文文笔最好

### 2.1 各榜单读数（2026-10～11）
| 模型 | 免费渠道（不绑卡） | EQ-Bench CW v3 Elo | EQ Longform | 真人榜 | 网文实测 | 结论 |
|---|---|---|---|---|---|---|
| **Gemini 4 Hydrogen**（11-12 发布） | Gemini API 免费档【已核定价页】，RPM/RPD 只在 AI Studio 里显示 | 未上榜 | 未上榜 | LMArena 中文分榜第 1（1630.6，11-22）【摘录 https://www.flowerclaw.tech/zh/ai-models/writing ，未直接核 LMArena】 | 模板评分 2.5；18/25 章用台词收尾；同人设定 119 条符合 88 条、硬伤 1 条（3.8 Flash 为 80 条、3 条）。毛病：脑内“算账”旁白偏密，平均段长 34.5 字（真人 21.7），20 字以内短段占比 0.197（真人 0.488），连续多章亮底牌 + 反问收尾，有一次没按 5 章停【已核，自报】 | **首选写手** |
| Gemini 3.8 Flash（现用 3.x Flash 系） | 免费档【已核】 | 1747.9 | 76.8 | Hemingway 专家榜 1093（第 4），Text Arena 1485【已核 https://blog.lynxflow.co/posts/ai-novel-writing-model-benchmark-top20-2026-10/ 】 | 模板评分 19.6（最差）【已核】 | 退成备用，或只用来出场景卡 |
| GLM-5.3 / **GLM-5.3-Flash** | Flash：NVIDIA NIM 免费端点（40 RPM，不绑卡，用户已有 nvidia.com 登录）【摘录 https://mvalentsev.github.io/awesome-free-ai-coding/models/glm-5.3-flash/ 】。旗舰 GLM-5.3 没有稳定免费渠道（智谱官方收费） | GLM-5.3：2076.4（开源权重第 2）【已核 eqbench 摘录】 | GLM-5.3：81.8 | Hemingway 1053 | vibe-noveling 专门为 GLM 调过；马良评审团用它当裁判 | **第二写手 / 审稿首选**：和 Gemini 不同家族，做评委能避开同家族互相偏袒 |
| Kimi K3 / K3.1 Pro | **官方没有免费档**（$1 起充）【摘录 https://aitokenprice.com/free-ai-api 】；NIM 上的 K2.6 免费（旧一代） | K3.1 Pro 2172.6（第 2）；K3 2083 | K3 79.6 | Hemingway 1069 | 模板评分 0，但单轮吃进 100–350 万 token【已核，马良】 | 文笔强，但免费渠道只有旧版，不进主流程 |
| DeepSeek V4 / V4.1 Flash | 官方没有免费档（已被免费清单除名）；只有编程工具和第三方中转的免费路由（条款有风险） | V4 Flash 1559 | V4 Pro 75.6 | — | 模板评分 0；Foreverse 续写仿原著盲评第 1【摘录 https://foreverse.app/zh/blog/which-model-clones-your-novel-style 】；但社区反馈“上传番茄过不了签”（上一轮报告） | 不进主流程 |
| Qwen3.8-27B | Groq 免费（30 RPM / 1000 RPD）、OVH 等 | LoreWeaver 创作排第 39 | 53.3 区间【摘录，口径未核】 | — | — | 只适合做抽取类杂活 |
| gpt-oss-120b | Groq 免费 | 低 | 低 | — | — | 继续当结构审计员，**不做文笔评委** |
| Gemma 4 (31B) | AI Studio 免费、NIM 免费 | 中下 | 明显低于前列（分值未核） | — | — | 不推荐写正文 |

参考的中文评测榜：SuperCLUE-Writing 中文原生创意写作（最新一期是 2026-05，模型已过时）https://www.superclueai.com/specialized/Writing ；知音 / Zhiyin（繁体提示词，GPT-5.4 自己当评委）；WebNovelBench（EACL 2026 Findings，4000+ 本网文，但模型停在 2025-05，没有公开逐模型表）https://arxiv.org/abs/2505.14818 ；ChangJuan 整书中文故事评测（ACL 2026 Findings）https://aclanthology.org/2026.findings-acl.2044.pdf 。**目前没有覆盖 2026-11 免费模型的中文网文专项榜**，所以写手选型以马良同条件实测为主，EQ 和 Hemingway 只作交叉参考。

### 2.2 结论
- 写正文：**Gemini 4 Hydrogen（免费档）**，思考档位先试 medium 和 high。马良测的是 high；high 慢，5 本用了 8971 秒，3.8 Flash 只用 3997 秒。
- 审稿和评委：**GLM-5.3-Flash（NIM）** 管文笔和读者体验；**gpt-oss-120b（Groq）** 继续管结构和设定。两家都不是 Gemini 家族。
- 风险：Hydrogen 免费档的具体限额没有公开；免费档数据会被 Google 用来改进产品；Gemini API 不对中国大陆开放（Actions 在海外跑，不受影响）。

---

## 3. 网文专用微调模型 / LoRA、拆书数据与工具、黄金三章评估

### 3.1 微调模型（结论：免费 API 方案里都用不上，只能当备选）
| 模型 | 基座 / 用途 | 许可 | 能否接入我们 |
|---|---|---|---|
| [aikexue170/jev-novel-3-0.8b](https://huggingface.co/aikexue170/jev-novel-3-0.8b-bf16)（另有 4B、27B） | 句级“八股”判别：逐片观感曲线 + 信息密度，给出删 / 改动作；主集 Macro-F1 0.780，正常句误报 0.101；整句判烂阈值 p_bad ≥ 0.080 | Apache-2.0 | **可以**：官方要求 NVIDIA BF16 GPU。上一代 [jev-novel-2.5-0.8b-GGUF](https://huggingface.co/aikexue170/jev-novel-2.5-0.8b-GGUF) 能用 llama.cpp 在 CPU 上跑，但 Actions CPU 速度**未核**；也可以放 Kaggle / Colab 免费 GPU 批量跑 |
| [aikexue170/rewrite3-27b](https://huggingface.co/aikexue170/rewrite3-27b-bf16) | 由 JEV 打分驱动的网文改写，Qwen3.8-27B 基座；FP8 版 JEV 均值 0.0966，禁止连续照抄超过 15 字 | Apache-2.0 | 至少 16G 显存（IQ4_XS 15.5GB），免费 API 里没有 → 暂不用。**它的提示格式（句末附【p_bad】）可以照搬给 Hydrogen 做定点改写** |
| [wcn123/Qwen3.5-27B-WebNovel-Writer-zh](https://huggingface.co/wcn123/Qwen3.5-27B-WebNovel-Writer-zh)（含 GGUF） | 网文正文增强、骨架扩写；作者自述“Claude 直出朱雀一片红”才去微调 | 未核 | 要 GPU，不用 |
| [yuxinlu1 系列 LoRA](https://huggingface.co/yuxinlu1)（Qwen3.6-27B：犯罪悬疑 v2、**民俗恐怖 v2**、仙侠、现实） | 题材文风 LoRA；民俗恐怖和规则怪谈最接近 | 未核 | 要 GPU；社区反馈对白改善明显，但会改人称身份【摘录 https://huggingface.co/yuxinlu1/qwen3-6-27b-chinese-crime-fiction-lora-v2/discussions/1 】 |
| mikuhhn1239/qwen3-8b-novel-base-sft（669 本网文）、TanXS Qwen3-4B LoRA、zjml 凡人 LoRA 等 | 小模型 | 多为 apache-2.0 | 质量不如 Hydrogen，不用 |
| 反例 | CSDN 作者用 16GB 显卡跑了 16 次 QLoRA（0.5B–35B），**全部没去掉 AI 味**【摘录 https://blog.csdn.net/loopne/article/details/163174137 】 | — | 说明自己微调不是捷径 |

### 3.2 拆书 / 爆款数据 / 黄金三章评估
| 工具 | 能做什么 | 许可 | 用法 |
|---|---|---|---|
| oh-story `story-long-analyze`（上一轮已列，这里补细节） | 先拆黄金三章并给五维评分（开篇钩子 / 主角 / 爽点…），确认后再全量拆：每章 10–40 个情节点、情绪折线、爽点频率、文风档案带 4–6 段原文锚点 | MIT | 拆 3 本规则怪谈 / 全民求生头部书的前 20 章，产出“节奏索引”和统计指纹，**原文不进仓库** |
| [QQ-L-XX/novel-deconstruct](https://github.com/QQ-L-XX/novel-deconstruct) | 输入番茄链接后自动解码字体反爬，做定量扫描（10 章 × 8 项：句长、短句比、“了”字密度、对话比）+ 场景级拆解 | MIT | 定量部分正好给验收标准当基线。爬取正文有平台条款风险，**只在本地跑，只留统计** |
| [good-saltfish/novel-deconstruct](https://github.com/good-saltfish/novel-deconstruct) | 用代码切章，LLM 只做摘要，每个情节点带字符偏移和原文 quote | "Other"（未核） | 备选 |
| linux.sb 的 chaishu CLI | 五维拆书手册 + `validate/kb add` 入库 | 未核 | 备选 |
| [famameilin/NovelIQ](https://github.com/famameilin/NovelIQ) | 全本量化：情感 / 节奏曲线、关系图谱、伏笔追踪 | Apache-2.0，4★ | 太重，不用 |
| 黄金三章评估 | ① tance-mang `/webnovel:review` 六维（MIT）；② kaigongai 收录的 golden-three-chapters-review：十维责编表、单独审前 200 字抓力、章尾钩子单独打分（**包内无许可证**）；③ 马良免费“黄金三章体检”（闭源在线，只能人工用）；④ fanqie-radar 六维仿写适合度（上一轮） | — | 用 ①，评委换成 GLM-5.3-Flash，再加 ② 的“前 200 字”和“章尾钩子”两个单项 |

没有找到公开的“番茄爆款 → 追读率”标注数据集。ChapterRL 用的读者续读数据没有公开【未核】。

---

## 4. 结论：升级到“直出”的 Top 5 改动

现有流程：InkOS 写 → check_chapter.sh 体检（sloptrim 等）→ spot_fix.py 定点修（≤2 轮）→ 不过就进待精修。

### ① 写手换成 Gemini 4 Hydrogen，审稿加 GLM-5.3-Flash（换不同家族）
- **做什么**：LiteLLM 里加 `gemini-4-hydrogen`（免费档）当主写手，3.x Flash 降为备用；NVIDIA NIM 加 `z-ai/glm-5.3-flash` 当文笔和读者评委；gpt-oss-120b 保留做结构审计。先用第 1–5 章章纲，对 Hydrogen 的 medium 和 high 各写一遍，做 A/B 对比。
- **依据**：模板评分 19.6 → 2.5、设定准确率 80 → 88、LMArena 中文第 1（见 §2）。
- **预期效果**：sloptrim / JEV 命中大幅减少，spot_fix 触发率下降（具体幅度要在我们的书上实测，马良数据只作参考）。
- **额外开销**：调用次数不变；单章耗时可能翻倍（high 档）。免费额度要先在 AI Studio 看清楚。NIM 每月请求量有上限（第三方页写 40 RPM / 10000 RPD，**未核**）。注册 NIM key 前先问用户。
- **要防的毛病**：Hydrogen 的脑内算账旁白、段落过长、章尾套路雷同、不按指令停笔。分别靠 ②③⑤ 来压，并且每次只让它写一章。

### ② 每章写之前加“场景卡 + 读懂校验”（Lite v0.2 三段式）
- **做什么**：InkOS `write next` 之前调用一次，用 gpt-oss-120b 或 Hydrogen low 档生成场景卡，字段照 Lite v0.2 的 8 项，再加“本章打赏 / 规则反噬节点”和“本章可拍的一场戏（短剧用）”。读懂校验的复述用脚本和 InkOS 真相文件比对，人物、地点、规则名对不上就重做场景卡，不写正文。对白多的章节再加一张对白-动作编排表。细纲规则里写入 novel-base 的“事件冷却 + 切入模式轮换 + 非终局不解决主线”。
- **预期效果**：在正文出来之前拦住“人物全知”“这章没推进”“设定打脸”。这些是番茄“结构失常 / 前后矛盾”的主要来源，也是 InkOS 单章审计之后返工最贵的地方。
- **额外开销**：每章多 1 次调用（对白章多 2 次），输入约 5–10K token。错误挡在场景卡阶段，可以省下整章重写。

### ③ 文风锚定做成硬门禁（风格圣经 + 统计闸门）
- **做什么**：用 QQ-L-XX/novel-deconstruct 的定量项或 InkOS `style analyze`，对 3 本对标书前 20 章做统计，算 μ±σ（句长、段长、20 字以内短段占比、对话行占比、逗号 / 句号 / 问号 / 叹号密度），写进 style_profile。check_chapter.sh 加一条：**任一项偏离超过 1σ，或句长偏差超过 30%、对话占比偏差超过 15 个百分点，就退回重写**（阈值来自 tyxben）。few-shot 只用我们自己验收通过的章节，800–1200 字。
- **预期效果**：直接对准 Hydrogen 已知的短板（短段 0.197 对真人 0.488），也防止写到 100 章后文风漂移。
- **额外开销**：0 次 API 调用（纯脚本），注入约 300 token。

### ④ 定点修改由 JEVnovel 3 句级判别驱动（sloptrim 保留做词表闸门）
- **做什么**：体检阶段对每句跑 jev-novel-3-0.8b（或 GGUF 版 2.5），拿到 p_bad 和逐片的删 / 改动作。spot_fix 只送 p_bad ≥ 0.08 的句子，按 rewrite3 的格式在句末附【分数】，交给 Hydrogen 改写。“删”类直接删，“改”类重写，重写时套 shuorenhua“原位”档和 fiction-humanizer-zh 的规则。
- **预期效果**：比只查词表更准（会抓“没有套话词、但读着像 AI”的句子），误报 0.101，好句子误伤少。改完再打一次分，必须严格低于改前，借 novel-writing-pipeline 的“差分门禁”。
- **额外开销**：0 次 API 调用。运行环境二选一：Actions CPU 跑 GGUF（每章约 150–250 句，耗时**未测**），或者每 5 章打包到 Kaggle 免费 GPU。先在分支上测一章耗时再定。

### ⑤ 关键章才做“2 候选 + 去偏择优”，其余章节单稿
- **做什么**：只对黄金三章、每卷高潮、每 10 章的验收章，用**两种不同切入方式**（动作切入 vs 对白切入，因为 Hydrogen 可能忽略 temperature）各写一版。先按确定性指标淘汰（JEV 均值、sloptrim、③ 的统计偏离、章尾类型），剩下的再交给 GLM-5.3-Flash 做读者模拟两两对比：三类读者 × 四维（照 PlotPilot 的思路），正反两个顺序各比一次，不一致就判平，按确定性分数取。**禁止只凭“哪版文笔更好”选。**
- **预期效果**：开篇和高潮是签约评估和读者留存最敏感的位置，这里的提升最值钱；去偏能避免越挑越像 AI。
- **额外开销**：这些章每章 +1 次写作、+2 次评审。按约 10% 章节计算，全书总调用量增加约 15–20%。

不建议现在做：自训 LoRA / 微调（要 GPU，反例很多）；整书接入 rewrite3-27B（要 16G 以上显存）；全量 best-of-n（额度扛不住，还会被评委偏差带偏）。

---

## 5. “直出验收标准”清单（决定何时开写全书）

**怎么验收**：用定稿流程无人值守连续跑第 1–20 章（覆盖黄金三章 + 第一个小高潮），中途不做任何人工修改。下面全部达标才开写全书；不达标就只改流程，然后重跑这 20 章。

### A. 可量化指标（脚本自动判定）
| # | 指标 | 门槛 | 依据 / 说明 |
|---|---|---|---|
| A1 | 一次通过率 | 20 章里 ≥ 18 章在 spot_fix ≤ 2 轮内过全部闸门，0 章进“待精修” | “直出”的定义本身 |
| A2 | 去味指数（现有） | 每章 ≥ 95（第 5 章现为 98） | 现有基线 |
| A3 | sloptrim-zh 分 | 每章进入最低改动档（具体分档以脚本输出为准） | 上一轮 |
| A4 | JEV 句级 | 全章 p_bad 均值 ≤ 0.10，判烂句占比 ≤ 8%，没有一句 ≥ 0.2 | JEV README：<0.08 算干净，0.08–0.12 是正常改写区间，>0.2 是明显 AI 味。**占比门槛是我们自定的，要先拿对标书真人章节校准** |
| A5 | 文风统计 | 句长、段长、20 字以内短段占比、对话行占比、标点密度，都在对标书 μ±1σ 以内；短段占比 ≥ 0.35 | 真人 0.488 / Hydrogen 0.197（马良） |
| A6 | 章尾 | 20 章里 ≥ 50% 断在事件进行中；同一种收尾句式（亮底牌 + 反问）不连续超过 2 章 | 上一轮报告中热门书 56–57%；Hydrogen 的已知毛病 |
| A7 | 跨章重复 | inkbone 整书体检：回声率不比对标书高；全书套话 Top10 没有单项每万字 ≥ 3 次 | 上一轮 inkbone |
| A8 | 一致性 | ConStory-Checker 对 1–20 章：0 条严重矛盾（人物、时间线、规则） | 上一轮 |
| A9 | 场景卡兑现 | 场景卡里“必须发生的事件”100% 写到；伏笔兑现率 ≥ 60%（到期的伏笔） | Lite v0.2；Pv233 硬门禁 |
| A10 | 篇幅 | 每章字数落在目标区间（建议 2200–3200 字）；没有超写或少写 | Hydrogen 曾经多写 |
| A11 | 朱雀抽检（只作参考） | 抽 3 章，都不能落在“AI 特征”档；结果不作硬门槛 | 朱雀官方说不能作处罚依据，结果也会波动（上一轮） |

### B. 人读检查（用户读第 1、2、3、10、20 章，每章 5 分钟）
1. 前 300 字里出事了吗？读完第 1 章，能用一句话说清“打赏越多死得越快”这条规则吗？
2. 每章至少一个规则推进或爽点；第 3 章结尾有短期目标，也有代价。
3. 主角每章至少做一次主动选择，并且付出代价；没有“想了想就懂了”的空转。
4. 遮住名字，能听出是谁在说话吗？有没有人在“汇报”剧情？
5. 有没有总结句、说教、对天表决心、脑内大段算账（Hydrogen 的毛病）？
6. 打赏 → 反噬的因果链能自圆其说吗？有没有前后打脸？
7. 短剧适配：每章能挑出一个能拍的反转画面吗？
8. **盲读**：把我们的 2 章和对标书的 2 章打乱顺序给用户。用户分不出哪两章是 AI 写的，或者对我们的章节说“想点下一章”，才算过。

### C. 判定规则
- A1–A10 全部达标，加上 B 项至少 7/8 → **开写全书**，以后每 10 章自动复跑 A4–A8。
- 只有 A11 或个别 B 项不过 → 允许开写，下一批定向修。
- A1、A4、A5、A8 任一项不过 → 不开写，回到 §4 对应的改动。

---

## 6. 待核实 / 风险
- Gemini 4 Hydrogen 免费档的 RPM / RPD 不公开，必须在 AI Studio 看；“忽略 temperature”是 Vertex 文档的说法，AI Studio 端**未核**。
- 马良写作的数据都是厂商自测，参考书和提示词都是它自己的；我们的题材（规则怪谈）要自己 A/B。
- JEVnovel 在 GitHub Actions CPU 上的速度、GGUF 2.5 版和 3 代 BF16 版的精度差异，都**没测**。
- NVIDIA NIM 免费端点“限额可能变化”；GLM-5.3 / Kimi K3 的 NIM 端点已标 Deprecated（只有 GLM-5.3-Flash 还在列）【摘录 https://prompthacker.ai/free-llm 】。
- PlotPilot 许可是 "Other"，golden-three-chapters-review 包内没有许可证：只借思路，不复制代码。
- 爬取番茄正文做拆书有平台条款和版权风险：只在本地跑，只保留统计。
- 注册任何新平台（NVIDIA NIM API key 等）前，先征得用户同意。
