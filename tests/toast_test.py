"""顶部 Toast 服务测试：类型归一化、默认标题、堆叠上限、关闭与自动消失。"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from models.state import toast_state  # noqa: E402
from services import toast  # noqa: E402


def setup_function():
    toast.clear()


def teardown_function():
    toast.clear()


def test_types_titles_and_aliases():
    first = toast.info("普通提示")
    assert toast_state.items[-1] == {
        "id": first, "kind": "info", "title": "提示", "message": "普通提示",
    }

    toast.show("注意一下", "wang")            # warn 的常见误拼也接受
    assert toast_state.items[-1]["kind"] == "warn"
    assert toast_state.items[-1]["title"] == "注意"

    toast.show("出错了", "err")
    assert toast_state.items[-1]["kind"] == "error"
    assert toast_state.items[-1]["title"] == "出错了"

    toast.success("成功", title="已保存")
    assert toast_state.items[-1]["kind"] == "success"
    assert toast_state.items[-1]["title"] == "已保存"

    toast.show("未知类型", "mystery")
    assert toast_state.items[-1]["kind"] == "info"


def test_stack_limit_dedupe_and_manual_dismiss():
    ids = [toast.info(f"消息 {i}", duration=0) for i in range(4)]
    assert len(toast_state.items) == toast.MAX_VISIBLE == 3
    assert [item["id"] for item in toast_state.items] == ids[-3:]

    duplicate = toast.info("消息 3", duration=0)
    assert len(toast_state.items) == 3
    assert toast_state.items[-1]["id"] == duplicate
    assert sum(1 for item in toast_state.items if item["message"] == "消息 3") == 1

    toast.dismiss(duplicate)
    assert all(item["id"] != duplicate for item in toast_state.items)
    toast.dismiss("not-an-id")                 # 非法 id 静默忽略
    assert len(toast_state.items) == 2


async def test_auto_dismiss_and_persistent_toast():
    short = toast.info("马上消失", duration=0.06)
    persistent = toast.error("需要手动关闭", duration=0)
    await asyncio.sleep(0.02)
    assert any(item["id"] == short for item in toast_state.items)
    await asyncio.sleep(0.10)
    ids = [item["id"] for item in toast_state.items]
    assert short not in ids
    assert persistent in ids
    toast.dismiss(persistent)
    assert toast_state.items == ()
