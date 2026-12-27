"""服务端调音链路回归测试：PCM 上传、最新帧队列、失败回退本地识别。"""

import asyncio
import sys
from contextlib import suppress
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core.tracker import PitchTracker  # noqa: E402
from models.settings import settings_state  # noqa: E402
from models.state import pitch_state, tuner_state  # noqa: E402
from services import api, tuner  # noqa: E402


async def wait_for(predicate, timeout: float = 1.5):
    for _ in range(int(timeout / 0.01)):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("等待条件超时")


@pytest.fixture(autouse=True)
def reset_tuner():
    api.configure(transport=None, base_url=None)
    tuner._tracker = PitchTracker()
    tuner._analyzer = None
    tuner._frame_queue = None
    tuner._analysis_task = None
    tuner._message = None
    tuner_state.mode = "auto"
    tuner_state.locked = None
    tuner_state.detected = None
    tuner_state.running = True
    tuner_state.last_update = 0.0
    settings_state.a4 = 440.0
    pitch_state.reset()
    yield
    tuner_state.running = False
    api.configure(transport=None, base_url=None)
    tuner_state.detected = None
    pitch_state.reset()


async def test_analyze_pitch_uploads_raw_pcm_and_returns_frequency():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(
            method=request.method,
            path=request.url.path,
            sample_rate=request.url.params.get("sample_rate"),
            content_type=request.headers.get("content-type"),
            body=request.content,
        )
        return httpx.Response(
            200,
            json={
                "code": 200,
                "msg": "音高分析",
                "data": {
                    "frequency": 109.96,
                    "confidence": 0.99,
                    "rms": 0.08,
                    "algorithm": "audioflux-pitchyin",
                },
            },
        )

    api.configure(
        transport=httpx.MockTransport(handler), base_url="http://tuner.test"
    )
    frame = b"\x01\x00" * 4096
    result = await api.analyze_pitch(frame, sample_rate=16000)

    assert seen["method"] == "POST"
    assert seen["path"] == "/v1/tuner/analyze"
    assert seen["sample_rate"] == "16000"
    assert seen["content_type"] == "application/octet-stream"
    assert seen["body"] == frame
    assert result["frequency"] == 109.96
    assert result["algorithm"] == "audioflux-pitchyin"


async def test_analyze_pitch_rejects_malformed_result():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200, json={"code": 200, "msg": "ok", "data": {"confidence": 0.9}}
        )
    )
    api.configure(transport=transport, base_url="http://tuner.test")
    with pytest.raises(api.ApiError, match="格式不正确"):
        await api.analyze_pitch(b"\x00" * 8192)


def test_pending_queue_keeps_only_latest_frame():
    tuner._frame_queue = asyncio.Queue(maxsize=1)
    tuner._on_frame(b"old")
    tuner._on_frame(b"new")
    assert tuner._frame_queue.get_nowait() == b"new"
    assert tuner._frame_queue.empty()


async def test_server_result_updates_tuner_state(monkeypatch):
    calls = []

    async def fake_analyze(frame, sample_rate=16000):
        calls.append((frame, sample_rate))
        return {"frequency": 108.0, "algorithm": "audioflux-pitchyin"}

    monkeypatch.setattr(api, "analyze_pitch", fake_analyze)
    tuner._frame_queue = asyncio.Queue(maxsize=1)
    task = asyncio.create_task(tuner._analysis_loop())
    try:
        tuner._on_frame(b"frame")
        await wait_for(lambda: pitch_state.note == "A2")
        assert calls == [(b"frame", 16000)]
        assert pitch_state.freq == pytest.approx(108.0, abs=1.0)
        assert pitch_state.cents < 0
        assert tuner_state.detected == "A2"
    finally:
        tuner_state.running = False
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def test_server_failure_falls_back_to_local_for_this_capture(monkeypatch):
    remote_calls = []
    local_frames = []
    messages = []

    async def failing_analyze(frame, sample_rate=16000):
        remote_calls.append(frame)
        raise api.ApiError("连不上服务器")

    def fake_local(frame):
        local_frames.append(frame)
        return 108.0

    monkeypatch.setattr(api, "analyze_pitch", failing_analyze)
    monkeypatch.setattr(tuner, "_analyze_locally", fake_local)
    tuner._message = lambda text, kind="info", **kw: messages.append((text, kind))
    tuner._frame_queue = asyncio.Queue(maxsize=1)
    task = asyncio.create_task(tuner._analysis_loop())
    try:
        tuner._on_frame(b"first")
        await wait_for(lambda: pitch_state.note == "A2")
        tuner._on_frame(b"second")
        await wait_for(lambda: len(local_frames) == 2)
        assert remote_calls == [b"first"]
        assert local_frames == [b"first", b"second"]
        assert len(messages) == 1
        assert messages[0][1] == "warn"
        assert "本地识别" in messages[0][0]
    finally:
        tuner_state.running = False
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
