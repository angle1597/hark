# quant · TA-23 资金流向派 / TA-36 MACD 趋势指标派 每日信号与模拟盘

研究观察，不构成投资建议。Hark 不替用户在券商下单。

- 规则来源：选手档案 TA-23、TA-36（计算口径/入场/加仓/出场/否决/熔断按原文），总纲 v1.1（数据契约 T-1、撮合与费用、第八节判罚）。
- 用户设定：每策略 10 万元、单票持有、仓位按档案分级；只做沪深主板 + 10 只主流 ETF。
- 数据：akshare/腾讯/新浪/东财免费接口；东财 push2 在 Actions 海外机房常被限流，失败按档案降级并写入 data_degraded。
- 运行：`.github/workflows/quant.yml`，交易日北京时间 16:30 自动；可手动 workflow_dispatch。
- 输出：`signals/YYYY-MM-DD_TA-xx.json`（档案⑦契约），`latest.json`（面板汇总），`state/`（模拟盘状态、净值、自建资金流快照）。
- 实现中档案未定义需补足的细节见 `strategies.py` 的 INTERPRETATIONS（也写进 latest.json）。
