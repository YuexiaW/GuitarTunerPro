"""调准提示音回归测试：移动端必须不申请音频焦点，避免录音插件被暂停。"""

import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import flet_audio  # noqa: E402

from services import notify  # noqa: E402


def setup_function():
    notify._last = 0.0
    notify._page = None
    notify._player = None


def teardown_function():
    notify._last = 0.0
    notify._page = None
    notify._player = None


def test_mobile_chime_context_uses_mix_with_others():
    """mixWithOthers 在 Android 对应 AUDIOFOCUS_NONE：录音不会收到焦点丢失。"""
    context = notify._audio_context()
    assert context.focus is flet_audio.AudioFocus.MIX_WITH_OTHERS
    assert context.respect_silence is False


def test_bind_attaches_player_with_non_interrupting_context(monkeypatch):
    seen = {}

    class FakeAudio:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    fake_module = SimpleNamespace(
        Audio=FakeAudio,
        AudioContext=flet_audio.AudioContext,
        AudioFocus=flet_audio.AudioFocus,
    )
    page = SimpleNamespace(services=[])

    monkeypatch.setattr(notify, "winsound", None)
    monkeypatch.setattr(notify, "flet_audio", fake_module)
    notify.bind(page)

    assert len(page.services) == 1
    assert seen["src"] == notify.CHIME.name
    context = seen["context"]
    assert context.focus is flet_audio.AudioFocus.MIX_WITH_OTHERS


def test_tuned_schedules_mobile_playback(monkeypatch):
    class FakeAudio:
        async def play(self):
            pass

    player = FakeAudio()
    runs = []
    # run_task 只记录处理器，验证 tuned() 把播放交给事件循环，而不是同步 await 阻塞。
    page = SimpleNamespace(run_task=lambda handler, *args, **kwargs: runs.append(handler))
    monkeypatch.setattr(notify, "winsound", None)
    monkeypatch.setattr(notify, "_page", page)
    monkeypatch.setattr(notify, "_player", player)

    notify.tuned()

    assert runs == [player.play]
    assert notify._last > 0
    assert time.time() - notify._last < 1
