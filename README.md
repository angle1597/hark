# hark
## 《全民空岛》自动写作
- Actions → write-novel → Run workflow：chapters=本轮章数，chain=yes 自动续跑，rounds_left=最多续跑轮数。
- 仓库根目录放一个 STOP 文件即停止。
- 模型：Gemini → Groq → OpenRouter 免费档轮换（work/llm.py）。Actions 预算 $0，超额即停，不扣费。
