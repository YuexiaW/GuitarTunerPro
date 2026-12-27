"""services/toast.py —— 全局顶部提示：info / success / warn / error

页面和调音服务只调用这里的 info / success / warn / error（或 show(..., kind=...)），
实际渲染在 components/top_toast.py —— 固定在页面顶部居中、可堆叠、自动消失、可手动关闭。

类型别名：
  info                          提示
  success / ok                  完成 / 成功
  warn / warning / wang        注意（兼容常见拼写/口误）
  error / err                   出错
"""

import asyncio

from models.state import toast_state

MAX_VISIBLE = 3

DEFAULT_TITLES = {
    "info": "提示",
    "success": "完成",
    "warn": "注意",
    "error": "出错了",
}

DEFAULT_SECONDS = {
    "info": 3.2,
    "success": 2.6,
    "warn": 4.0,
    "error": 4.8,
}

_ALIASES = {
    "info": "info",
    "information": "info",
    "success": "success",
    "ok": "success",
    "done": "success",
    "warn": "warn",
    "warning": "warn",
    "wang": "warn",
    "error": "error",
    "err": "error",
}

_seq = 0
_timers: dict[int, asyncio.Task] = {}


def _normalize_kind(kind) -> str:
    return _ALIASES.get(str(kind or "info").strip().lower(), "info")


def _remove(toast_id: int, *, cancel_timer: bool = True) -> None:
    if cancel_timer:
        task = _timers.pop(toast_id, None)
        if task is not None and not task.done():
            try:
                current = asyncio.current_task()
            except RuntimeError:
                current = None
            if task is not current:
                task.cancel()
    else:
        _timers.pop(toast_id, None)
    items = toast_state.items
    kept = tuple(item for item in items if item["id"] != toast_id)
    if len(kept) != len(items):
        toast_state.items = kept


async def _expire(toast_id: int, seconds: float) -> None:
    try:
        await asyncio.sleep(seconds)
    except asyncio.CancelledError:
        return
    _remove(toast_id, cancel_timer=False)


def show(message, kind="info", *, title: str | None = None,
         duration: float | None = None) -> int | None:
    """显示一条顶部提示，返回 id；空消息不显示并返回 None。

    duration 为空时按类型取默认秒数；传 0 表示不自动关闭（仍可手动关）。
    """
    global _seq
    text = str(message or "").strip()
    if not text:
        return None
    level = _normalize_kind(kind)
    title_text = str(title).strip() if title else DEFAULT_TITLES[level]
    seconds = DEFAULT_SECONDS[level] if duration is None else max(0.0, float(duration))

    # 同类型同文案不叠罗汉：先移除旧的，再放到最新位置
    for old in tuple(toast_state.items):
        if old["kind"] == level and old["title"] == title_text and old["message"] == text:
            _remove(old["id"])

    _seq += 1
    toast_id = _seq
    item = {"id": toast_id, "kind": level, "title": title_text, "message": text}
    items = toast_state.items + (item,)
    if len(items) > MAX_VISIBLE:
        for old in items[:-MAX_VISIBLE]:
            task = _timers.pop(old["id"], None)
            if task is not None and not task.done():
                task.cancel()
        items = items[-MAX_VISIBLE:]
    toast_state.items = items

    if seconds > 0:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            _timers[toast_id] = loop.create_task(_expire(toast_id, seconds))
    return toast_id


def dismiss(toast_id: int) -> None:
    """手动关闭某条提示（点关闭按钮时用）。"""
    try:
        _remove(int(toast_id))
    except (TypeError, ValueError):
        pass


def clear() -> None:
    """清空所有提示并取消计时（测试/切换会话用）。"""
    global _seq
    for task in list(_timers.values()):
        if not task.done():
            task.cancel()
    _timers.clear()
    _seq = 0
    if toast_state.items:
        toast_state.items = ()


def info(message, **kwargs):
    return show(message, "info", **kwargs)


def success(message, **kwargs):
    return show(message, "success", **kwargs)


def warn(message, **kwargs):
    return show(message, "warn", **kwargs)


def error(message, **kwargs):
    return show(message, "error", **kwargs)


__all__ = [
    "DEFAULT_SECONDS",
    "DEFAULT_TITLES",
    "MAX_VISIBLE",
    "clear",
    "dismiss",
    "error",
    "info",
    "show",
    "success",
    "warn",
]
