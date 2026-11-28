"""LiteLLM 自定义回调：把 Groq 每个模型当天（UTC）的请求数和 token 记到 engine/reports/groq-ledger.json，供限速守卫读取。"""
import json, os, datetime, threading
from litellm.integrations.custom_logger import CustomLogger
PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports", "groq-ledger.json")
_lock = threading.Lock()
class GroqLedger(CustomLogger):
    def _rec(self, kwargs, response_obj):
        lp = kwargs.get("litellm_params") or {}
        prov = lp.get("custom_llm_provider") or ""
        model = kwargs.get("model") or ""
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
    def log_success_event(self, kwargs, response_obj, start_time, end_time): self._rec(kwargs, response_obj)
    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time): self._rec(kwargs, response_obj)
ledger = GroqLedger()
