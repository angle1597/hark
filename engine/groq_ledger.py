"""LiteLLM 自定义回调：把 Groq 每个模型当天（UTC）的请求数和 token 记到 engine/reports/groq-ledger.json，供限速守卫读取。"""
import json, os, datetime, threading
from litellm.integrations.custom_logger import CustomLogger
PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports", "groq-ledger.json")
_lock = threading.Lock()
def _secs(a, b):
    try: d = b - a; return round(d.total_seconds() if hasattr(d, 'total_seconds') else float(d), 1)
    except Exception: return None
class GroqLedger(CustomLogger):
    def _rec(self, kwargs, response_obj, start_time=None, end_time=None):
        lp = kwargs.get("litellm_params") or {}
        prov = lp.get("custom_llm_provider") or ""
        model = kwargs.get("model") or ""
        try:  # 每次成功调用记一行：实际服务的模型、耗时、token（不含任何密钥）
            tok0 = getattr(getattr(response_obj, "usage", None), "total_tokens", None)
            with _lock, open(os.path.join(os.path.dirname(PATH), "model_calls.jsonl"), "a") as f:
                f.write(json.dumps({"t": datetime.datetime.utcnow().isoformat(timespec="seconds"), "group": (kwargs.get("litellm_params") or {}).get("model_group") or (kwargs.get("metadata") or {}).get("model_group"),
                                    "model": str(model), "secs": _secs(start_time, end_time), "tokens": tok0}) + "\n")
        except Exception: pass
        if prov != "groq" and not str(model).startswith("groq/"): return
        model = str(model).replace("groq/", "")
        tok = 0
        try: tok = int(getattr(response_obj, "usage", None).total_tokens)
        except Exception: pass
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        with _lock:
            try: d = json.load(open(PATH))
            except Exception: d = {}
            m = d.setdefault(day, {}).setdefault(model, {"requests": 0, "tokens": 0})
            m["requests"] += 1; m["tokens"] += tok
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            json.dump(d, open(PATH, "w"), indent=1)
    def log_success_event(self, kwargs, response_obj, start_time, end_time): self._t = True; self._rec(kwargs, response_obj, start_time, end_time)
    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time): self._t = True; self._rec(kwargs, response_obj, start_time, end_time)
ledger = GroqLedger()
