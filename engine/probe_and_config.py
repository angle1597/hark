#!/usr/bin/env python3
"""探测三家免费端点可用模型与限额，生成 LiteLLM 代理配置（按每家 RPM/TPM 节流 + 429 退避 + 跨家回退）。
不打印任何密钥。输出：engine/litellm.yaml（不含明文密钥，用 os.environ 引用）、engine/reports/probe.json"""
import os, json, urllib.request, urllib.error
G, Q, O = os.getenv("GEMINI_API_KEY"), os.getenv("GROQ_API_KEY"), os.getenv("OPENROUTER_API_KEY")
rep = {}

def get(url, headers=None, data=None):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    try:
        r = urllib.request.urlopen(req, timeout=60)
        return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()[:400]
    except Exception as e:
        return 0, {}, str(e)[:200]

# Gemini：列出支持 generateContent 的 flash 模型
gem = []
if G:
    s, h, b = get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", {"x-goog-api-key": G})
    if s == 200:
        for m in json.loads(b).get("models", []):
            n = m["name"].split("/")[-1]
            if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in n and not any(x in n for x in ["image", "tts", "audio", "live", "embedding", "exp"]):
                gem.append({"id": n, "in": m.get("inputTokenLimit"), "out": m.get("outputTokenLimit")})
    rep["gemini_status"] = s
rep["gemini_models"] = gem
pref = ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.8-flash", "gemini-3-flash", "gemini-2.5-flash", "gemini-flash-latest"]
ids = [m["id"] for m in gem]
gem_pick = [p for p in pref if p in ids][:2] or [i for i in ids if "lite" not in i][:2]
gem_lite = [i for i in ids if "lite" in i][:1]

# Groq：模型列表 + 用一次极小请求读限额头
groq_pick = []
if Q:
    s, h, b = get("https://api.groq.com/openai/v1/models", {"Authorization": f"Bearer {Q}"})
    gids = [m["id"] for m in json.loads(b).get("data", [])] if s == 200 else []
    rep["groq_models"] = gids
    for want in ["moonshotai/kimi-k2-instruct-0905", "moonshotai/kimi-k2-instruct", "openai/gpt-oss-120b", "llama-3.3-70b-versatile"]:
        if want in gids:
            groq_pick.append(want)
    groq_pick = groq_pick[:2]
    lim = {}
    for m in groq_pick:
        s, h, b = get("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {Q}", "Content-Type": "application/json"},
                      json.dumps({"model": m, "messages": [{"role": "user", "content": "1"}], "max_tokens": 1}).encode())
        lim[m] = {k: v for k, v in h.items() if k.lower().startswith("x-ratelimit")}
        lim[m]["status"] = s
    rep["groq_limits"] = lim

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

# —— 生成 LiteLLM 配置：rpm/tpm 取各家免费档的保守值（低于公开上限，避免被封）
dep = []
def add(group, model, key_env, rpm, tpm=None, extra=None):
    p = {"model": model, "api_key": f"os.environ/{key_env}", "rpm": rpm}
    if tpm: p["tpm"] = tpm
    if extra: p.update(extra)
    dep.append({"model_name": group, "litellm_params": p})
for m in gem_pick: add("novel", f"gemini/{m}", "GEMINI_API_KEY", 8, 200000)
for m in gem_lite: add("novel-lite", f"gemini/{m}", "GEMINI_API_KEY", 12, 200000)
for m in groq_pick: add("novel-groq", f"groq/{m}", "GROQ_API_KEY", 20, 8000)
for m in or_pick: add("novel-or", f"openrouter/{m}", "OPENROUTER_API_KEY", 12)
groups = [g for g in ["novel", "novel-or", "novel-groq", "novel-lite"] if any(d["model_name"] == g for d in dep)]
primary = groups[0]
fall = [{primary: [g for g in groups if g != primary]}]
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
          "  enable_pre_call_checks: true",
          f"  fallbacks: {json.dumps(fall)}",
          f"  context_window_fallbacks: {json.dumps(fall)}",
          "litellm_settings:", "  drop_params: true", "  request_timeout: 900", "  num_retries: 4",
          "general_settings:", "  master_key: sk-local-only"]
open("engine/litellm.yaml", "w").write("\n".join(lines) + "\n")
rep["primary_group"] = primary
rep["deployments"] = [d["litellm_params"]["model"] for d in dep]
os.makedirs("engine/reports", exist_ok=True)
json.dump(rep, open("engine/reports/probe.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({"primary": primary, "deployments": rep["deployments"]}, ensure_ascii=False))
