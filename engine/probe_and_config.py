#!/usr/bin/env python3
"""探测三家免费端点可用模型与限额，生成 LiteLLM 代理配置（按每家 RPM/TPM 节流 + 429 退避 + 跨家回退）。
不打印任何密钥。输出：engine/litellm.yaml（不含明文密钥，用 os.environ 引用）、engine/reports/probe.json"""
import os, json, urllib.request, urllib.error
G, Q, O = os.getenv("GEMINI_API_KEY"), os.getenv("GROQ_API_KEY"), os.getenv("OPENROUTER_API_KEY")
rep = {}

def get(url, headers=None, data=None):
    # Groq 走 Cloudflare，默认 Python-urllib UA 会被 1010 拦截（不是密钥问题），带一个常规 UA
    h = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) hark-engine-probe/1.0", **(headers or {})}
    req = urllib.request.Request(url, headers=h, data=data)
    try:
        r = urllib.request.urlopen(req, timeout=60)
        return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()[:400]
    except Exception as e:
        return 0, {}, str(e)[:200]

# Gemini：列出可用模型（免费层 2026-11：Flash 系列每个模型 5 RPM/20 RPD；Flash-Lite 15 RPM/500 RPD；Gemma 4 30 RPM/14400 RPD）
gem = []
if G:
    s_, h, b = get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=300", {"x-goog-api-key": G})
    if s_ == 200:
        for m in json.loads(b).get("models", []):
            n = m["name"].split("/")[-1]
            if "generateContent" in m.get("supportedGenerationMethods", []) and not any(x in n for x in ["image", "tts", "audio", "live", "embedding", "robotics", "omni"]):
                gem.append({"id": n, "in": m.get("inputTokenLimit"), "out": m.get("outputTokenLimit")})
    rep["gemini_status"] = s_
rep["gemini_models"] = gem
ids = [m["id"] for m in gem]
def pick(cands, n): return [c for c in cands if c in ids][:n]
# 2026-11-28 用户要求：12-01 前统一只用 3.x Flash / Flash-Lite（不再用 2.5、Gemma、preview 别名）
gem_flash = pick(["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"], 4)
gem_lite = pick(["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"], 2)
gem_gemma = []
rep["gemini_picked"] = {"flash": gem_flash, "lite": gem_lite}
# Groq：Llama 3.3-70B 等已于 8-16 下线。审稿用 openai/gpt-oss-120b，备 qwen/qwen3.8-27b。
# 免费档每模型每天 1000 次 / 20 万 token，按八成用；当天已到线的模型（groq_ledger 记账）本轮不配。
groq_pick, groq_tpm = [], {}
if Q:
    s, h, b = get("https://api.groq.com/openai/v1/models", {"Authorization": f"Bearer {Q}"})
    rep["groq_models_status"] = s
    rep["groq_models"] = [m["id"] for m in json.loads(b).get("data", [])] if s == 200 else []
    try:
        import sys; sys.path.insert(0, "engine"); from groq_guard import exhausted
        ex, _ = exhausted()
    except Exception:
        ex = []
    lim = {}
    for m in ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]:
        s, h, b = get("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {Q}", "Content-Type": "application/json"},
                      json.dumps({"model": m, "messages": [{"role": "user", "content": "1"}], "max_tokens": 8}).encode())
        hh = {k.lower(): v for k, v in h.items()}
        lim[m] = {k: v for k, v in hh.items() if k.startswith("x-ratelimit")}
        lim[m]["status"] = s
        if s != 200: lim[m]["error"] = b[:160]
        if s in (200, 429) and m not in ex:
            groq_pick.append(m)
            try: groq_tpm[m] = int(int(hh.get("x-ratelimit-limit-tokens", "8000")) * 0.8)
            except ValueError: groq_tpm[m] = 6400
    rep["groq_limits"] = lim
    rep["groq_exhausted_today"] = ex
else:
    rep["groq_models_status"] = "no GROQ_API_KEY"

# OpenRouter：账户限额 + 免费模型
or_pick = []
if O:
    s, h, b = get("https://openrouter.ai/api/v1/key", {"Authorization": f"Bearer {O}"})
    if s == 200:
        d = json.loads(b).get("data", {})
        rep["openrouter_key"] = {k: d.get(k) for k in ["is_free_tier", "limit", "limit_remaining", "usage", "rate_limit"]}
    s, h, b = get("https://openrouter.ai/api/v1/models")
    fids = [m["id"] for m in json.loads(b).get("data", []) if m["id"].endswith(":free")] if s == 200 else []
    rep["openrouter_free_models"] = fids
    for want in ["deepseek/deepseek-chat-v3-0324:free", "deepseek/deepseek-v3.2:free", "qwen/qwen3-235b-a22b:free", "moonshotai/kimi-k2:free", "z-ai/glm-4.5-air:free"]:
        if want in fids:
            or_pick.append(want)
    if not or_pick:
        or_pick = [i for i in fids if any(x in i for x in ["deepseek", "qwen3", "kimi", "glm"])][:2]
    or_pick = or_pick[:2]

# —— 生成 LiteLLM 配置：rpm/tpm 取各家免费档公开值的 80% 左右（宁慢勿封）
dep = []
def add(group, model, key_env, rpm, tpm=None, extra=None):
    p = {"model": model, "api_key": f"os.environ/{key_env}", "rpm": rpm}
    if tpm: p["tpm"] = tpm
    if extra: p.update(extra)
    dep.append({"model_name": group, "litellm_params": p})
# 写手专用：Flash（质量最好但每模型只有 20 次/天），多个 Flash 模型各自计额
# 2026-11-28 rules-horror：写手由 WRITER 环境变量选（gemma=Gemma 4 31B 每天 14400 次；flash=3.x Flash 每模型 20 次/天）
WRITER = os.getenv("WRITER", "flash")
if WRITER == "gemma" and "gemma-4-31b-it" in ids:
    # 直连探一次 Gemma（带/不带 systemInstruction），记录状态，不打印密钥
    gp = {}
    for tag, body in {"with_system": {"systemInstruction": {"parts": [{"text": "只回答一个字"}]}, "contents": [{"role": "user", "parts": [{"text": "1+1=?"}]}]},
                      "no_system": {"contents": [{"role": "user", "parts": [{"text": "1+1=? 只回答数字"}]}]}}.items():
        s_, h_, b_ = get("https://generativelanguage.googleapis.com/v1beta/models/gemma-4-31b-it:generateContent", {"x-goog-api-key": G, "Content-Type": "application/json"}, json.dumps(body).encode())
        gp[tag] = {"status": s_, "body": b_[:300]}
    rep["gemma_probe"] = gp
    add("novel-writer", "gemini/gemma-4-31b-it", "GEMINI_API_KEY", 20, int(os.getenv("GEMMA_TPM", "15000")),
        {"supports_system_message": gp["with_system"]["status"] == 200})
    rep["writer_model"] = "gemma-4-31b-it"
else:
    for m in gem_flash: add("novel-writer", f"gemini/{m}", "GEMINI_API_KEY", 4, 200000)
    rep["writer_model"] = gem_flash
# 主力：Flash-Lite（500 次/天/模型）
for m in gem_lite: add("novel", f"gemini/{m}", "GEMINI_API_KEY", 12, 200000)
# 大额度兜底：Gemma 4（14400 次/天，TPM 未公开，按 15K 保守估）
for m in gem_gemma: add("novel-gemma", f"gemini/{m}", "GEMINI_API_KEY", 24, 15000)
for m in or_pick: add("novel-or", f"openrouter/{m}", "OPENROUTER_API_KEY", 16)
# 审稿：Groq（每分钟按其限额头的八成；每天八成由 groq_guard/groq_ledger 守）
if os.getenv("ZAI_API_KEY"):
    add("novel-review", "openai/glm-4.7-flash", "ZAI_API_KEY", 8, None,
        {"api_base": "https://api.z.ai/api/paas/v4/", "max_parallel_requests": 1, "extra_body": {"thinking": {"type": "disabled"}}})
    rep["review_model"] = "glm-4.7-flash"
else:
    for m in groq_pick: add("novel-review", f"groq/{m}", "GROQ_API_KEY", 24, groq_tpm.get(m, 6400))
# 细纲：最强的免费 Flash（单独一组，只用于一次性生成细纲）
if gem_flash: add("novel-outline", f"gemini/{gem_flash[0]}", "GEMINI_API_KEY", 4, 200000)
order = ["novel", "novel-or", "novel-gemma"]
groups = [g for g in order if any(d["model_name"] == g for d in dep)]
if not groups:
    json.dump(rep, open('engine/reports/probe.json','w'), ensure_ascii=False, indent=1) if os.path.isdir('engine/reports') else None
    raise SystemExit('没有可用的免费模型部署')
primary = groups[0]
fall = [{primary: [g for g in groups if g != primary]}]
if any(d["model_name"] == "novel-writer" for d in dep):
    fall.append({"novel-writer": groups})
if groq_pick or os.getenv("ZAI_API_KEY"):
    fall.append({"novel-review": groups})
if gem_flash:
    fall.append({"novel-outline": ["novel-writer"] + groups})
rep["review_group"] = "novel-review" if (groq_pick or os.getenv("ZAI_API_KEY")) else primary
writer = "novel-writer" if any(d["model_name"] == "novel-writer" for d in dep) else primary
rep["writer_group"] = writer
lines = ["model_list:"]
for d in dep:
    lines.append(f"  - model_name: {d['model_name']}")
    lines.append("    litellm_params:")
    for k, v in d["litellm_params"].items():
        lines.append(f"      {k}: {json.dumps(v)}")
lines += ["router_settings:",
          "  routing_strategy: usage-based-routing-v2",  # 按 rpm/tpm 记账，满了就不往该部署发
          "  num_retries: 4", "  retry_after: 20",        # 429 至少等 20s，若响应带 retry-after 则按它
          "  allowed_fails: 2", "  cooldown_time: 90",     # 连续失败的部署冷却 90s
          "  enable_pre_call_checks: false",  # 2026-11-28：LiteLLM 不认识 gemma-4-31b-it 的上下文长度，预检会静默把写手请求全转去 Flash-Lite
          f"  fallbacks: {json.dumps(fall)}",
          f"  context_window_fallbacks: {json.dumps(fall)}",
          "litellm_settings:", "  drop_params: true", "  callbacks: groq_ledger.ledger", "  request_timeout: 900", "  num_retries: 4",
          "general_settings:", "  master_key: sk-local-only"]
open("engine/litellm.yaml", "w").write("\n".join(lines) + "\n")
open("engine/litellm-nocb.yaml", "w").write("\n".join(l for l in lines if "groq_ledger" not in l) + "\n")
rep["primary_group"] = primary
rep["deployments"] = [d["litellm_params"]["model"] for d in dep]
os.makedirs("engine/reports", exist_ok=True)
json.dump(rep, open("engine/reports/probe.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({"primary": primary, "writer": writer, "deployments": rep["deployments"]}, ensure_ascii=False))
