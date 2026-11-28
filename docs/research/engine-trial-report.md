# 写作引擎试用报告（2026-11-28）

结论：选 InkOS（Narcooo/inkos，npm @actalk/inkos 1.8.0），前面加 LiteLLM 代理（BerriAI/litellm）做限速。改动只限 engine-trial 分支，没有碰 main。

试跑：run 46125973963，成功。建书、导入4章、写第5章一共17分钟，36次请求，429出现0次。
第5章：3958字。InkOS 自审通过，但状态记为 state-degraded，所以自动连写停了。旧体检没过：毒句式9处，humanizer 85，禁用词「一丝」1处。
Token：第5章约 10.6 万（输入 9.6 万，输出 1 万）。
产量估算：按 Gemini 免费额度，每天约 60–70 章，一本要 2–3 天。
问题：Groq 和 OpenRouter 两把密钥探测都失败了。

分支上的文件：.github/workflows/engine-trial.yml、engine/probe_and_config.py、engine/build_inputs.py、engine/inkos-project/、engine/reports/、novel/engine-trial/第005章.md
