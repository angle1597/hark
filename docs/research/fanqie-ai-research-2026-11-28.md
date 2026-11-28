# AI写番茄网文：一线实战调研（2026-11-28）
对象书：《全民空岛：打赏越多，死得越快》（空岛求生 + 直播打赏反噬 + 贵宾猎杀）
方法：只用 web_search / web_fetch。标【已核】=打开原文核对过；【摘录】=只看到搜索摘要；【二手/未核】=转述或疑似营销。

## 0. 最关键的一条（改变打法）
- 2026-10-12起，Lv.0/Lv.1 作者新建作品只能走「完本签约」：写完并达分类字数（15万或30万，按主分类，以创建作品页为准）才能申请；整书一次审核；签约前读者看不到、搜不到、没稿费；申请后正文锁定，签约后不可改不可删；每本共3次申请机会，用完永久不能签。10-12前已建的书不受影响。【已核：界面新闻 https://www.jiemian.com/article/15182681.html ；希路路克 https://xiluluke.com/280】
- Lv.2 门槛：等级分≥3200，且成长分≥200、稿费分≥3000（=单部作品近12个月到手稿费≥3000元，含短故事）。【摘录：知乎 https://zhuanlan.zhihu.com/p/2093812443302606466 ；苟成神 https://gouchengshen.com 】
- 发文规则第二版（10-20起）：每账号每天最多新建1部连载+1部完本，每月≤3部长篇；Lv0–1 连载每天<2万字、每月<40万字；完本模式作品每日更新本数和字数「不限」。【官方通知 https://fanqienovel.com/writer/zone/article/7639950766869839897 ；细节转述 https://news.shorstory.com/zh/articles/daily-2026-10-22/】

## 1. 真实案例（≥8个）
| # | 案例 | 题材/规模 | 工具流程 | 结果 | 来源 | 可信度 |
|---|---|---|---|---|---|---|
| 1 | 上班族3天写27万字《晚上我是三界大帝》 | 都市脑洞，3卷120章，每章2000-2500 | TRAE SOLO 并行写，卷→章拆解 | 通过签约评估（2026-04，旧连载规则） | https://forum.trae.cn/t/topic/8648 | 摘录 |
| 2 | Lany小生 短故事 | 女性情感短篇 6000字+ | Codex/Claude/DeepSeek/豆包，分段生成+人工判断，自制BookFlow | 4月1613.71、5月427.69、6月330.57元，合计2371.97元后停 | https://x.com/LanyXiaosheng/article/2098976065326612886 | 已核 |
| 3 | 希路路克 | 男频首秀挂0被切；女频同人约100章崩 | 买299元课→自造软件3个月失败→Antigravity+Gemini+自有提示词 | 稿费共1503元（98/762/643）；验证期前两天万量；主收入是社群学费5364元 | https://xiluluke.com/280 | 已核 |
| 4 | doaipm 作者 | 番茄31本签约，共2740万字，全AI | 多模型 | 最好一本103万字、1078人在读、评分8.5；最长166万字在读0；朱雀能认出 | https://doaipm.com/zh/blog/ai-detector-vs-bestseller/ | 已核 |
| 5 | 《岳飞：这一世我不做忠臣》 | 历史脑洞 | Gemini + StoryAlter，大纲人工两天 | 自称收益1.8万元 | https://juejin.cn/post/7617796378903101455 | 摘录；疑与#4同一作者且推广自家工具（StoryAlter），1.8万与1078在读需打折看 |
| 6 | V2EX vicalloy | 10万字24章《他们都劝我冷静，然后我疯了》 | LangChain Deep Agents+SKILL，Markdown存设定；DeepSeek 一章1–2元 | 签约通过，推荐审核未过 | https://www.v2ex.com/t/1200633 | 已核 |
| 7 | V2EX rimworld | 长篇，写到43章 | OpenClaw + GPT-5.4 xhigh，每半小时续写，含一致性/逻辑检查 | 签约；收入0；烧约500美元token；读着平淡、从25章重构 | https://www.v2ex.com/t/1200128 | 摘录 |
| 8 | 腾讯云作者 短篇悬疑 | 8部签约 | WorkBuddy技能+朱雀API，7项量化参数 | 疑似AI 44.91%→38.20%，4个月8篇全签 | https://developer.cloud.tencent.com/article/2763240 | 已核 |
| 9 | 流情博客 | 2天20万字100章 | 与AI边讨论边写，skill自动上传草稿箱 | 过5万签约、8万评估、完结 | https://liuqingwushui.top/archives/199/ | 摘录 |
| 10 | 烧饼社区 | 长篇，16天 | — | 9-02过推荐后开始给流（收益数在图片里，未读到） | https://linux.sb/topic/22666 | 已核（数字缺） |
| 11 | 烧饼社区同作者流程帖 | — | oh-story-claudecode skill + opencode + GLM；DeepSeek V4 Flash「上传番茄过不了签」 | 结论：当副业不行，拆文/审查最耗token | https://linux.sb/topic/22998 | 摘录 |
| 12 | linux.do Kangtai | 在读3万人 | — | 断更7天后每天一两块；称不标AI会被卡审核 | https://linux.do/t/topic/2134398 | 摘录 |
| 13 | 资速达 代写 | 爽文 | DeepSeek推剧情+GPT出正文+人工润色 | 稿费800元（客户付） | https://www.zisuda.com/ai-generated-web-novel-fanqie-monetization-deepseek-gpt-workflow | 摘录 |
| 14 | 知乎汇总 | — | Claude+DeepSeek写50万字API成本6.5元、收益5.19元；150万字赚1805元；98%签约作者月入<2500 | — | https://zhuanlan.zhihu.com/p/2083259027425965429 | 二手/未核（页面标注疑似AI生成） |
翻车共性：题材选错首秀挂0；主线推进过快（一卷内容半卷讲完）；吃设定（人物复活、多出亲戚、地名姓氏错）；文风呆板/平淡过不了推荐；沉迷造工具不开书；token成本吃掉收益；规则收紧后「抽卡」玩法失效。

## 2. 题材热度与开篇
- 男频当前最热：悬疑脑洞（无限流/规则怪谈/恐怖游戏/全民求生），阅读榜第1《骇夜：我在恐怖游戏里暴富》约297–300万在读；《全球死考：刚下刑场你让我去考试》标签含「全民求生」，7天+61.2万在读（11-13→11-20）。【novelcatch https://novelcatch.com/ 、https://novelcatch.com/rank】
- 规则怪谈、推理在升温（10月下旬，13本规则怪谈里10本在涨）；校花扎堆在跌。【https://novelcatch.com/weekly/2026-w43】
- 番茄男频能跑起来的共性：「一句话讲清的怪规则 + 专钻规则漏洞的主角」；末世从打丧尸转向「天灾+囤物资+副本求生」。【马良写作 https://maliangwriter.com/blog/web-novel-idea-brainstorm-real-run/ ，书名热度为其智能体抓取、未逐本核】
- 但悬疑脑洞被判为红海（榜首在读动辄269万）。【蛙蛙写作 https://wawawriter.com/notes/article/6af07e225f39f537625b8961】
- 空岛求生本身：番茄上「全民空岛」类以种田/建造为主，在读一般（如《全民：浮空岛求生，我能看见提示》约4万在读、179万字）；游戏体育新书榜11-28榜首17.8万，求生类只有《班级求生》3.7万。【https://fanqienovel.com/keyword/10862405 ；https://www.fanqiehub.com/ranking （游戏体育新书榜 11-28）】
- 相近卖点有先例：《末世死考：开局天使魅魔三选一》科幻末世43.6万在读；《怪谈直播间！》热度32万。【https://daosearch.io/fanqie/rankings?lang=zh&rank_type=newbook ；马良写作同上】
- 判断：我们的「打赏=催命」是一条反常规则，天然适配当下最热的「规则怪谈+全民求生」；若写成空岛种田爽文，就落进在读一般的老赛道。建议往悬疑脑洞/规则向定位（分类以后台可选为准），空岛只做舞台。
- 黄金三章：第一章入局（异常出现、主角在场、≤3个人物、前300字有事）、第二章加压（规则露出、主角付出行动）、第三章承诺（短期目标+代价，接到长线）。【https://maliangwriter.com/blog/golden-three-chapters-check-guide ；番茄编辑避雷汇总 https://github.com/wangyongxin0522/fanqie-writing-guide/blob/main/02-%E6%96%B0%E6%89%8B%E4%B8%93%E5%8C%BA.md】
- 爽点密度：番茄编辑「300字一个小看点、500字一个小钩子、每章末一个悬念」；小爽点每章≥1、中爽点每3–5章1个、大爽点每卷高潮。【https://www.xs91.com/archives/4373.html ；https://maliangwriter.com/blog/novel-pacing-hook-design-guide/】（二手转述编辑观点）
- 章尾：热门书约56–57%章尾断在事件进行中，最后一句常是台词；AI常停在事后并下结论、表决心、看天色。给写作模型写「禁用清单+坏例子」反而更差（命中从0%升到33%），禁用清单只留给审校。【https://maliangwriter.com/blog/novel-chapter-end-hooks-techniques】

## 3. AI检测
- 番茄判的是「AI粗制滥造/空洞水文/格式混乱/结构失常」这类行为，不公布AI率分数线；手段=技术监测+人工+读者举报；处置=拒签、减少分发、限更、下架7/30天/永久。【签约标准转述 https://www.feelfish.com/zh/resources/news/2026-09-24 ；经济观察报 http://www.eeo.com.cn/2026/0704/942600.shtml ；马良规则汇总 https://maliangwriter.com/guides/platforms/ai-content-policy】
- 体量：5月拒签11.27万本、6月拒签10万+、8月拒签16.3万本、处置6.1万本。【https://weibo.com/7689872312/Rj7UZo6XV （番茄作家助手官方微博）】
- 朱雀：免费，未登录5次/天、登录20次/天；结果分人工/疑似AI/AI特征三档；官方自己说不能作处罚依据；误判和波动大（《剑来》测出100%疑似AI；同稿复测33%→19%）。【https://doaipm.com/zh/blog/ai-detector-vs-bestseller/ ；https://post.smzdm.com/p/avgd6p9m/ ；https://post.smzdm.com/p/a2644o67/】
- 最容易被判AI的写法：「时间+地点+人物+做了什么」句式、四字叠词、烂梗；越精炼越工整越像AI；句长/标点过匀；模板词（眉头紧锁、嘴角微微上扬）；破折号连句、省略号、「不是A，是B」；一段四五个字的短句；怪比喻；总结上一句；上帝视角；出戏名词（物理、压强）。【smzdm https://post.smzdm.com/p/a2644o67/ ；炼字工坊 https://www.sohu.com/a/1035451336_122451566 ；腾讯云 https://developer.cloud.tencent.com/article/2763240 ；linux.do https://linux.do/t/topic/3196718 、https://linux.do/t/topic/2492950?page=3】
- 合规的降味方法（作者实测）：量化参数（段长15±3字、句长15±2、逗号7.5–8/百字、句号约6/百字、问号≥5/千字、叹号2–4/千字）+外部脚本统计，不让AI自测自改；改标点、把碎句并回长句、内心戏改成自问、用动作细节代替形容词，不动情节。【腾讯云同上】
- 申报：必须如实勾选「是否使用AI」（《人工智能生成合成内容标识办法》2025-09-01施行）。有人称不标也推流，但多数建议标；未如实申报可能不过审。【https://www.jiemian.com/article/13435110.html ；https://post.smzdm.com/p/a26xd4qq/ ；https://linux.do/t/topic/2134398】
- 留好过程稿（大纲版本、章节修改记录）以备申诉。【https://xingyuai.vip/guide/fanqie-qianyue-ai-shengming】（二手）

## 4. 收益规则
- 只有签约作品有推荐、打赏、稿费。收入=广告分成（阅读+听书）+礼物（扣渠道费后70%）+全勤+版权等；保底/买断千字15–3000元只给业内高人气作者；稿费日每月第二个周四。【官方 https://fanqienovel.com/welfare/bzj-plan ；https://maliangwriter.com/guides/platforms/fanqie-income/】
- 连载模式：2万/5万/8万字各1次签约机会；8万字后可申请推荐评估（每本最多3次），评估过进7天验证期；全勤=有效过审满10万字次月起、月听读收益≥500元、日更4000或6000字、每月可请假1天、断更超15天取消福利。【https://maliangwriter.com/guides/platforms/fanqie-update-rules ；https://www.runmie.com/51306.html】
- 完本模式：起笔扬帆奖（签约30天内一次性启程奖+之后每月续航分成）、品质成就奖（看万字读完率等）、星燃计划（月听读过千+评分过7）；没有全勤。签约后还要过推荐评估才进验证期。【https://www.wangwen666.com/post/326.html ；https://www.xs91.com/archives/5686.html ；https://www.runmie.com/51185.html】金额档位在官方图片里，未读到。
- 「上个月已有完本作者收入过万」只是传闻。【https://soloent.ai/zh/articles/fanqie-newbie-complete-before-sign】

## 5. 高效流程与工具
- 公认流程：脑洞选题→书名简介→简纲→黄金三章→卷纲→每章细纲（爽点+钩子+最后一拍）→分场景写→更新状态文件→审计→去味→人工精修。【linux.do https://linux.do/t/topic/2193391 ；Trae fanqie-novel-skill https://forum.trae.cn/t/topic/17215】
- 「拆书放血/多本拆书融梗」是最快出成绩的路子（社区观点）。【https://linux.do/t/topic/2193391】
- 工具：InkOS（CLI无人值守）、oh-story-claudecode（扫榜/拆文/写作/去AI味，349赞）、fanqie-novel-skill（Truth Files+27维审计）、去味skill：fiction-humanizer-zh / humanizer-zh / remove-ai-flavor-writing-skill。【https://linux.do/t/topic/1761796 ；https://linux.do/t/topic/2059487 ；https://linux.do/t/topic/2769062?page=2】
- 模型口碑：Gemini 有「无脑爽文感」、长上下文；Claude 稳重；GLM 尚可；DeepSeek V4 Flash 被反馈过不了签；Grok 限制少。【同上 linux.do、linux.sb 帖】
- 上下文技巧：头部放大纲和设定，尾部放本章安排，中间塞历史章节。【V2EX https://www.v2ex.com/t/1200633 回复】
- 常见坑：一键全自动直出；自造轮子（3个月200亿token一事无成）；禁用清单喂给写作模型；用AI给钩子打分；只看朱雀分不看完读率。

## 6. 对本书的建议
见对话汇报（三件事、节奏、风险清单）。
