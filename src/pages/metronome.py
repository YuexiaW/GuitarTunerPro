"""节拍器页：大号 BPM 读数 + 节拍灯 + 速度/拍号/重音控制 + 一体式启停

版式沿用新版首页的手机优先风格（一加 12 逻辑视口约 412×905，桌面预览约 377×830）：
  1. 渐变主卡：标题/待机状态、− / BPM / + 步进、速度术语、每拍会亮的节拍灯；
  2. 控制卡：BPM 滑杆（30–240）、常用预设、TAP 轻点测速、重音开关、拍号选择；
  3. 整宽主按钮：未运行是暖色渐变「开始节拍」，运行中变为「停止节拍」。

状态在 models.state.metronome_state，计时/点击声/停止逻辑在 services.metronome；
页面只读状态并调用服务。离开页面时 services.tuner.go 会停掉节拍器。
"""

import time

import flet as ft

from app.theme import ACCENT, FONT_DISPLAY, WARN, content_width, palette_of
from models.state import MetronomeState, ThemeState, metronome_state, theme_state
from services import metronome

METRONOME_MAX_WIDTH = 460
TAP_MAX_GAP = 2.4                 # 超过这个间隔的轻点视为重新开始一轮
TAP_MAX_TAPS = 6                  # 最多取最近 6 次轻点求平均


@ft.component
def MetronomePage():
    """零参入口（Router 用）"""
    return _Metronome(theme_state, metronome_state)


@ft.component
def _Metronome(theme: ThemeState, metro: MetronomeState):
    p = palette_of(theme.name)
    page = ft.context.page
    home_w = min(content_width(page), METRONOME_MAX_WIDTH)
    taps = ft.use_ref([])                  # 本页局部：TAP 测速的 perf_counter 时间戳

    def manual_bpm(value=None, delta: int | None = None):
        taps.current = []
        if delta is not None:
            metronome.adjust_bpm(delta)
        else:
            metronome.set_bpm(value)

    def on_tap(e=None):
        now = time.perf_counter()
        times = [t for t in taps.current if now - t <= TAP_MAX_GAP]
        times.append(now)
        times = times[-TAP_MAX_TAPS:]
        taps.current = times
        if len(times) >= 2:
            gaps = [times[i + 1] - times[i] for i in range(len(times) - 1)]
            avg = sum(gaps) / len(gaps)
            if avg > 0:
                metronome.set_bpm(round(60.0 / avg))

    return ft.Container(
        width=home_w,
        alignment=ft.Alignment(0, -1),
        content=ft.Column(
            width=home_w,
            spacing=12,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                _hero(p, metro, width=home_w,
                      on_minus=lambda e: manual_bpm(delta=-1),
                      on_plus=lambda e: manual_bpm(delta=1)),
                _controls(p, metro, width=home_w,
                          on_bpm=lambda v: manual_bpm(value=v),
                          on_preset=lambda v: manual_bpm(value=v),
                          on_tap=on_tap),
                _action_button(p, metro, page=page, width=home_w),
            ],
        ),
    )


# ============================================================
# 色彩 / 速度术语
# ============================================================
def _warm(p: dict) -> str:
    """亮琥珀：用于填充、描边、进度（浅色主题压深一点）"""
    return WARN if p["is_dark"] else "#D97706"


def _warm_fg(p: dict) -> str:
    """琥珀文字色：浅色主题下用更深的琥珀棕，保证对比度"""
    return WARN if p["is_dark"] else "#B45309"


def _tempo_name(bpm: int) -> str:
    """BPM → 常用速度术语（意大利语 + 中文）"""
    if bpm <= 60:
        return "Largo · 广板"
    if bpm <= 76:
        return "Adagio · 柔板"
    if bpm <= 108:
        return "Andante · 行板"
    if bpm <= 120:
        return "Moderato · 中板"
    if bpm <= 168:
        return "Allegro · 快板"
    if bpm <= 200:
        return "Presto · 急板"
    return "Prestissimo · 最急板"


# ============================================================
# 渐变速读卡：BPM 大数字 + 步进按钮 + 节拍灯
# ============================================================
def _hero(p: dict, metro: MetronomeState, *, width: float,
          on_minus, on_plus) -> ft.Container:
    inner_w = width - 36
    running = metro.running
    warm_fg = _warm_fg(p)

    badge = ft.Container(
        width=46, height=46,
        border_radius=ft.BorderRadius.all(15),
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
            colors=[WARN, "#FB923C"],
        ),
        alignment=ft.Alignment(0, 0),
        shadow=ft.BoxShadow(
            blur_radius=16, offset=ft.Offset(0, 6),
            color=ft.Colors.with_opacity(0.24, WARN),
        ),
        content=ft.Icon(ft.Icons.TIMER_ROUNDED, size=24, color=ft.Colors.WHITE),
    )
    title_col = ft.Column(
        spacing=0, tight=True, expand=True,
        controls=[
            ft.Text("节拍器", size=25, weight=ft.FontWeight.W_700, color=p["text"]),
            ft.Text(f"{metro.signature()} · 每小节 {metro.beats} 拍",
                    size=11, color=p["text_dim"], no_wrap=True),
        ],
    )
    status_fg = p["sel_text"] if running else p["text_dim"]
    status_pill = ft.Container(
        padding=ft.Padding.symmetric(horizontal=9, vertical=4),
        border_radius=ft.BorderRadius.all(13),
        bgcolor=(ft.Colors.with_opacity(0.16, ACCENT) if running else p["track_bg"]),
        border=ft.Border.all(
            1, ft.Colors.with_opacity(0.34, ACCENT) if running else p["surface_border"]
        ),
        content=ft.Row(
            spacing=5, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.GRAPHIC_EQ_ROUNDED if running else ft.Icons.TIMER_ROUNDED,
                        size=13, color=status_fg),
                ft.Text("运行中" if running else "待机", size=11,
                        weight=ft.FontWeight.W_600 if running else ft.FontWeight.W_500,
                        color=status_fg, no_wrap=True),
            ],
        ),
    )
    top = ft.Row(
        width=inner_w,
        spacing=11,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[badge, title_col, status_pill],
    )

    minus = _step_button(p, ft.Icons.REMOVE_ROUNDED, "减速 1 BPM", on_minus)
    plus = _step_button(p, ft.Icons.ADD_ROUNDED, "加速 1 BPM", on_plus)
    number = ft.Column(
        spacing=0, tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Text(str(metro.bpm), size=92, weight=ft.FontWeight.W_700,
                    color=warm_fg, text_align=ft.TextAlign.CENTER, font_family=FONT_DISPLAY),
            ft.Text("BPM", size=12, weight=ft.FontWeight.W_600,
                    color=p["text_dim"], font_family=FONT_DISPLAY),
        ],
    )
    tempo_row = ft.Row(
        width=inner_w,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[minus, number, plus],
    )
    mark = ft.Container(
        padding=ft.Padding.symmetric(vertical=4, horizontal=12),
        border_radius=ft.BorderRadius.all(12),
        bgcolor=ft.Colors.with_opacity(0.14, WARN),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.28, WARN)),
        content=ft.Text(_tempo_name(metro.bpm), size=12, weight=ft.FontWeight.W_600,
                        color=warm_fg, no_wrap=True),
    )
    dots = _beat_lights(p, metro)
    if running:
        beat_no = (metro.current_beat + 1) if metro.current_beat >= 0 else 1
        beat_text = f"第 {beat_no} 拍 · 共 {metro.beats} 拍"
    else:
        beat_text = "点击开始，稳稳跟上每一拍"

    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=15, horizontal=18),
        border_radius=ft.BorderRadius.all(30),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
            colors=p["hero_gradient"],
        ),
        border=ft.Border.all(
            1, ft.Colors.with_opacity(0.52, WARN) if running else p["surface_border"]
        ),
        shadow=ft.BoxShadow(
            blur_radius=28 if running else 24,
            offset=ft.Offset(0, 10),
            color=(ft.Colors.with_opacity(0.20 if p["is_dark"] else 0.14, WARN)
                   if running else
                   ft.Colors.with_opacity(0.24 if p["is_dark"] else 0.08, "#000000")),
        ),
        content=ft.Column(
            width=inner_w,
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                top,
                ft.Container(height=2),
                tempo_row,
                ft.Container(height=4),
                mark,
                ft.Container(height=12),
                dots,
                ft.Container(height=5),
                ft.Text(beat_text, size=11.5, weight=ft.FontWeight.W_500,
                        color=p["text_dim"], no_wrap=True),
            ],
        ),
    )


def _step_button(p: dict, icon, tooltip: str, on_click) -> ft.Container:
    return ft.Container(
        width=46, height=46,
        border_radius=ft.BorderRadius.all(23),
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
        alignment=ft.Alignment(0, 0),
        ink=True,
        tooltip=tooltip,
        on_click=on_click,
        content=ft.Icon(icon, size=24, color=p["text"]),
    )


def _beat_lights(p: dict, metro: MetronomeState) -> ft.Row:
    """每拍一颗灯：运行中当前拍放大发光；重音拍用暖琥珀，其余用主题绿。"""
    cells: list[ft.Control] = []
    for i in range(metro.beats):
        active = metro.running and metro.current_beat == i
        accented = metro.is_accent(i)
        tone = _warm(p) if accented else (ACCENT if p["is_dark"] else p["sel_text"])
        size = 16 if active else 9
        dot = ft.Container(
            width=size, height=size,
            border_radius=ft.BorderRadius.all(size / 2),
            bgcolor=tone if active else ft.Colors.with_opacity(0.20, p["text"]),
            animate=ft.Animation(110, ft.AnimationCurve.EASE_OUT),
            shadow=(ft.BoxShadow(
                blur_radius=13, offset=ft.Offset(0, 0),
                color=ft.Colors.with_opacity(0.62, tone),
            ) if active else None),
        )
        cells.append(ft.Container(width=25, height=25,
                                  alignment=ft.Alignment(0, 0), content=dot))
    return ft.Row(
        spacing=2,
        tight=True,
        alignment=ft.MainAxisAlignment.CENTER,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=cells,
    )


# ============================================================
# 控制卡：滑杆 + 预设 + TAP + 重音 + 拍号
# ============================================================
def _controls(p: dict, metro: MetronomeState, *, width: float, on_bpm,
              on_preset, on_tap) -> ft.Container:
    inner_w = width - 28
    warm = _warm(p)
    warm_fg = _warm_fg(p)

    slider = ft.Slider(
        width=inner_w,
        value=metro.bpm,
        min=metronome.BPM_MIN,
        max=metronome.BPM_MAX,
        divisions=metronome.BPM_MAX - metronome.BPM_MIN,
        label=f"{metro.bpm} BPM",
        active_color=warm,
        thumb_color=warm_fg,
        inactive_color=p["track_bg"],
        overlay_color=ft.Colors.with_opacity(0.10, WARN),
        on_change=lambda e: on_bpm(round(float(e.control.value))),
    )
    presets = ft.Row(
        width=inner_w,
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[_preset_chip(p, value, selected=metro.bpm == value, on_click=on_preset)
                  for value in metronome.BPM_PRESETS],
    )
    tap = ft.Container(
        key="metro_tap",
        expand=True,
        height=42,
        border_radius=ft.BorderRadius.all(14),
        bgcolor=ft.Colors.with_opacity(0.12, WARN),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, WARN)),
        alignment=ft.Alignment(0, 0),
        ink=True,
        tooltip="跟着节奏连续轻点（2 次以上），自动算出 BPM",
        on_click=on_tap,
        content=ft.Row(
            spacing=6, tight=True, alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.TOUCH_APP_ROUNDED, size=18, color=warm_fg),
                ft.Text("TAP 轻点测速", size=13, weight=ft.FontWeight.W_600,
                        color=warm_fg, no_wrap=True),
            ],
        ),
    )
    accent_on = metro.accent_enabled
    accent_fg = warm_fg if accent_on else p["text_dim"]
    accent = ft.Container(
        key="metro_accent",
        width=106, height=42,
        border_radius=ft.BorderRadius.all(14),
        bgcolor=(ft.Colors.with_opacity(0.12, WARN) if accent_on else p["track_bg"]),
        border=ft.Border.all(
            1, ft.Colors.with_opacity(0.30, WARN) if accent_on else p["surface_border"]
        ),
        alignment=ft.Alignment(0, 0),
        ink=True,
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
        tooltip="首拍重音开关（6/8 重第 1、4 拍）",
        on_click=lambda e: metronome.toggle_accent(),
        content=ft.Row(
            spacing=5, tight=True, alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.VOLUME_UP_ROUNDED if accent_on
                        else ft.Icons.VOLUME_OFF_ROUNDED, size=17, color=accent_fg),
                ft.Text("重音 · 开" if accent_on else "重音 · 关", size=12.5,
                        weight=ft.FontWeight.W_600 if accent_on else ft.FontWeight.W_500,
                        color=accent_fg, no_wrap=True),
            ],
        ),
    )
    actions = ft.Row(width=inner_w, spacing=8,
                     vertical_alignment=ft.CrossAxisAlignment.CENTER,
                     controls=[tap, accent])

    chips = ft.Row(
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[_signature_chip(p, name, selected=name == metro.signature())
                  for name, _beats, _unit in metronome.SIGNATURES],
    )
    signature_row = ft.Row(
        width=inner_w,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(spacing=6, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                   controls=[
                       ft.Icon(ft.Icons.AV_TIMER_ROUNDED, size=16, color=p["text_dim"]),
                       ft.Text("拍号", size=12, weight=ft.FontWeight.W_600,
                               color=p["text_dim"]),
                   ]),
            chips,
        ],
    )
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=12, horizontal=14),
        border_radius=ft.BorderRadius.all(26),
        bgcolor=p["surface"],
        border=ft.Border.all(1, p["surface_border"]),
        content=ft.Column(
            width=inner_w,
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                slider,
                ft.Container(height=2),
                presets,
                ft.Container(height=12),
                actions,
                ft.Container(height=12),
                ft.Container(width=inner_w, height=1, bgcolor=p["line"]),
                ft.Container(height=11),
                signature_row,
            ],
        ),
    )


def _preset_chip(p: dict, value: int, *, selected: bool, on_click) -> ft.Container:
    warm_fg = _warm_fg(p)
    style = dict(
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[WARN, "#FB923C"],
        ),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.35, WARN)),
    ) if selected else dict(
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
    )
    return ft.Container(
        key=f"metro_preset_{value}",
        expand=True,
        height=32,
        border_radius=ft.BorderRadius.all(11),
        alignment=ft.Alignment(0, 0),
        ink=True,
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
        tooltip=f"设为 {value} BPM · {_tempo_name(value)}",
        on_click=lambda e, v=value: on_click(v),
        **style,
        content=ft.Text(str(value), size=12, weight=ft.FontWeight.W_700,
                        color="#2B1600" if selected else p["text_dim"],
                        font_family=FONT_DISPLAY),
    )


def _signature_chip(p: dict, label: str, *, selected: bool) -> ft.Container:
    style = dict(
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[WARN, "#FB923C"],
        ),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.35, WARN)),
    ) if selected else dict(
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
    )
    return ft.Container(
        key=f"metro_sig_{label}",
        height=34,
        padding=ft.Padding.symmetric(horizontal=12),
        border_radius=ft.BorderRadius.all(11),
        alignment=ft.Alignment(0, 0),
        ink=True,
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
        tooltip=f"{label} 拍号",
        on_click=lambda e, v=label: metronome.set_signature(v),
        **style,
        content=ft.Text(label, size=12.5,
                        weight=ft.FontWeight.W_700 if selected else ft.FontWeight.W_500,
                        color="#2B1600" if selected else p["text_dim"]),
    )


# ============================================================
# 底部主按钮：开始节拍 / 停止节拍
# ============================================================
def _action_button(p: dict, metro: MetronomeState, *, page, width: float) -> ft.Container:
    warm_fg = _warm_fg(p)
    if metro.running:
        return ft.Container(
            key="metro_stop",
            width=width,
            height=56,
            border_radius=ft.BorderRadius.all(28),
            alignment=ft.Alignment(0, 0),
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            ink=True,
            on_click=lambda e: metronome.toggle(page),
            tooltip="停止节拍器",
            bgcolor=p["surface"],
            border=ft.Border.all(1, ft.Colors.with_opacity(0.45, WARN)),
            shadow=ft.BoxShadow(
                blur_radius=20, offset=ft.Offset(0, 8),
                color=ft.Colors.with_opacity(0.20 if p["is_dark"] else 0.12, WARN),
            ),
            content=ft.Row(
                spacing=8, tight=True,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.STOP_ROUNDED, size=21, color=warm_fg),
                    ft.Text("停止节拍", size=16.5, weight=ft.FontWeight.W_700,
                            color=p["text"]),
                ],
            ),
        )

    return ft.Container(
        key="metro_start",
        width=width,
        height=56,
        border_radius=ft.BorderRadius.all(28),
        alignment=ft.Alignment(0, 0),
        animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
        ink=True,
        on_click=lambda e: metronome.toggle(page),
        tooltip="开始打拍",
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[WARN, "#FB923C"],
        ),
        shadow=ft.BoxShadow(
            blur_radius=20, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.30 if p["is_dark"] else 0.24, WARN),
        ),
        content=ft.Row(
            spacing=8, tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.PLAY_ARROW_ROUNDED, size=24, color="#2B1600"),
                ft.Text("开始节拍", size=16.5, weight=ft.FontWeight.W_700,
                        color="#2B1600"),
            ],
        ),
    )
