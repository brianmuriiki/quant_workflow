import hashlib
import json
import re

def normalize_expression(expression):
    return re.sub(r"\s+", "", expression or "")

def simulation_fingerprint(expression, settings):
    payload = {"expression": normalize_expression(expression), "settings": settings}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
