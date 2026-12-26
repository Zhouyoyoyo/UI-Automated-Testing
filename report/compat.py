"""旧报告字段仅在读写边界转换，普通用例只使用通用业务字段和截图列表。"""

LEGACY_TEXT = {"login_status": "business_status", "login_message": "business_message"}


def normalize_attempt(attempt: dict) -> dict:
    """供旧 JSON 和旧 user_properties 共用，不修改上游的报告。"""
    result = attempt.copy()
    for old, key in LEGACY_TEXT.items():
        if old in attempt:
            result.setdefault(key, attempt[old])
    if not result.get("screenshots") and (path := result.get("screenshot")):
        result["screenshots"] = [{"path": path}]
    return result


def export_attempt(attempt: dict, *, live: bool) -> dict:
    """兼容旧 JSON 消费者。首张路径从列表派生，仅登录演示需要旧登录字段。"""
    result = normalize_attempt(attempt)
    if images := result.get("screenshots"):
        result["screenshot"] = images[0]["path"]
    if live:
        for old, key in LEGACY_TEXT.items():
            if key in result:
                result[old] = result[key]
    return result
