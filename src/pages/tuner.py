"""调音首页：读数卡（弧形表 + 音名/频率/调弦提示）+ 选弦/模式面板 + 主操作按钮

版式按手机竖屏（一加 12 逻辑视口约 412×905，桌面预览约 377×830）重新设计：
  1. 顶部是「实时读数卡」：弧形表盘和音名/频率叠在一起，外圈有绿区与游标；
     卡内底部是一条会随状态变色的反馈胶囊（偏低/偏高/已调准/正在聆听），
     把「差多少、往哪拧」直接说清楚；
  2. 中间是「识别模式」整宽分段控件 + 六根弦的 3×2 触控卡片，替代旧版装饰琴头；
  3. 底部只有一个主按钮：未监听时「开始调音」，监听中变成「停止调音」。

声明式：只读 pitch_state / tuner_state / settings_state / theme_state，
采集那边一改状态这里自己重渲染（订阅靠参数传进 _Tuner）。
"""

import flet as ft

from app.theme import ACCENT, FONT_DISPLAY, WARN, content_width, palette_of
from components.mode_switch import mode_switch
from components.string_picker import string_picker
from components.tuner_action import tuner_action
from components.tuner_dial import tuner_dial
from core.pitch import GUITAR_STRINGS, string_freqs
from models.settings import SettingsState, settings_state
from models.state import PitchState, ThemeState, TunerState, pitch_state, theme_state, tuner_state
from services.tuner import pick_string, set_mode, start_capture, stop_capture

NOTES = tuple(GUITAR_STRINGS)                                      # 6 弦 → 1 弦：E2 A2 D3 G3 B3 E4
STRING_NO = {note: len(NOTES) - i for i, note in enumerate(NOTES)}  # E2 → 6 … E4 → 1
HOME_MAX_WIDTH = 460            # 宽屏也别把手机尺寸的首页拉成一张大饼，居中限宽即可
HERO_RADIUS = 30
CARD_RADIUS = 24


@ft.component
def PitchPage():
    """零参入口（Router 用）"""
    return _Tuner(theme_state, pitch_state, tuner_state, settings_state)


@ft.component
def _Tuner(theme: ThemeState, pitch: PitchState, tuner: TunerState,
           settings: SettingsState):
    p = palette_of(theme.name)                 # 读参数里的 observable = 订阅
    page = ft.context.page
    home_w = min(content_width(page), HOME_MAX_WIDTH)
    strings = string_freqs(settings.a4)
    active = tuner.active_string()
    has_pitch = pitch.has_pitch()
    running = tuner.running

    hero = _hero_card(p, pitch, tuner, has_pitch=has_pitch, running=running,
                      strings=strings, a4=settings.a4, width=home_w)
    controls = _controls_card(p, tuner, strings=strings, active=active, width=home_w)
    action = tuner_action(p, running=running, on_start=start_capture,
                          on_stop=stop_capture, width=home_w)

    return ft.Container(
        width=home_w,
        alignment=ft.Alignment(0, -1),
        content=ft.Column(
            width=home_w,
            spacing=12,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[hero, controls, action],
        ),
    )


# ---------------------------------------------------------------------------
# 读数卡：顶栏状态 + 弧形表与中央读数 + 底部调弦反馈
# ---------------------------------------------------------------------------
def _hero_card(p: dict, pitch: PitchState, tuner: TunerState, *,
               has_pitch: bool, running: bool, strings: dict[str, float],
               a4: float, width: float) -> ft.Container:
    inner_w = width - 36
    in_tune = has_pitch and pitch.in_tune
    tone = ACCENT if in_tune else WARN

    if has_pitch:
        border = ft.Colors.with_opacity(0.48, tone)
        glow_color = ACCENT if in_tune else WARN
        shadow = ft.BoxShadow(
            blur_radius=28, offset=ft.Offset(0, 10),
            color=ft.Colors.with_opacity(0.20 if p["is_dark"] else 0.14, glow_color),
        )
    else:
        border = p["surface_border"]
        shadow = ft.BoxShadow(
            blur_radius=26, offset=ft.Offset(0, 10),
            color=ft.Colors.with_opacity(0.26 if p["is_dark"] else 0.08, "#000000"),
        )

    status_fg = p["sel_text"] if running else p["text_dim"]
    status = ft.Container(
        padding=ft.Padding.symmetric(horizontal=9, vertical=4),
        border_radius=ft.BorderRadius.all(13),
        bgcolor=(ft.Colors.with_opacity(0.16, ACCENT) if running else p["track_bg"]),
        border=ft.Border.all(
            1, ft.Colors.with_opacity(0.34, ACCENT) if running else p["surface_border"]
        ),
        content=ft.Row(
            spacing=5, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.MIC_ROUNDED if running else ft.Icons.MIC_NONE_ROUNDED,
                        size=13, color=status_fg),
                ft.Text("正在聆听" if running else "麦克风未开启", size=11,
                        weight=ft.FontWeight.W_600 if running else ft.FontWeight.W_500,
                        color=status_fg, no_wrap=True),
            ],
        ),
    )
    header = ft.Row(
        width=inner_w,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            status,
            ft.Text(f"A4 · {a4:g} Hz", size=11, color=p["text_faint"], no_wrap=True),
        ],
    )

    center = _dial_center(p, pitch, tuner, has_pitch=has_pitch,
                          strings=strings, running=running)
    dial = tuner_dial(
        p,
        cents=pitch.cents if has_pitch else None,
        in_tune=in_tune,
        listening=running,
        center=center,
        readout_top=50 if (has_pitch or (tuner.precise() and tuner.locked)) else 38,
    )
    controls: list[ft.Control] = [header, ft.Container(height=2), dial]
    if has_pitch:
        # 目标信息放在弧表下方：弧上有游标和进度弧，放在弧内会与它们重叠。
        number = STRING_NO.get(pitch.note)
        target = strings.get(pitch.note)
        if number is not None and target is not None:
            controls.extend([
                ft.Container(height=3),
                ft.Text(f"第 {number} 弦  ·  目标 {target:.2f} Hz", size=11,
                        weight=ft.FontWeight.W_500, color=p["text_dim"], no_wrap=True),
                ft.Container(height=7),
            ])
        else:
            controls.append(ft.Container(height=4))
    else:
        controls.append(ft.Container(height=4))
    controls.append(_feedback(p, pitch, tuner, has_pitch=has_pitch, running=running,
                              width=inner_w))

    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=14, horizontal=18),
        border_radius=ft.BorderRadius.all(HERO_RADIUS),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
            colors=p["hero_gradient"],
        ),
        border=ft.Border.all(1, border),
        shadow=shadow,
        content=ft.Column(
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=controls,
        ),
    )


def _dial_center(p: dict, pitch: PitchState, tuner: TunerState, *,
                 has_pitch: bool, strings: dict[str, float], running: bool) -> ft.Control:
    """弧内读数：有读数给 音名 + 当前频率；精准待机给 目标音名 + 目标频率；否则给等待图标。"""
    if has_pitch:
        # 达标时用主题的强调字色：深色下是亮绿，浅色下自动换成压深的绿才清楚
        note_color = p["sel_text"] if pitch.in_tune else p["text"]
        return ft.Column(
            spacing=0, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(pitch.note, size=86, weight=ft.FontWeight.W_700,
                        color=note_color, height=100, text_align=ft.TextAlign.CENTER,
                        font_family=FONT_DISPLAY),
                ft.Text(f"{pitch.freq:.1f} Hz", size=23, weight=ft.FontWeight.W_600,
                        color=p["text"], no_wrap=True, font_family=FONT_DISPLAY),
            ],
        )

    target = tuner.locked if tuner.precise() else None
    if target:
        return ft.Column(
            spacing=0, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(f"目标 · 第 {STRING_NO[target]} 弦", size=11,
                        weight=ft.FontWeight.W_500, color=p["text_dim"], no_wrap=True),
                ft.Text(target, size=86, weight=ft.FontWeight.W_700,
                        color=p["text_dim"], height=100, text_align=ft.TextAlign.CENTER,
                        font_family=FONT_DISPLAY),
                ft.Text(f"{strings[target]:.2f} Hz", size=22, weight=ft.FontWeight.W_600,
                        color=p["text_dim"], no_wrap=True, font_family=FONT_DISPLAY),
            ],
        )

    emblem_fg = p["sel_text"]
    return ft.Column(
        spacing=3, tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(
                width=84, height=84,
                border_radius=ft.BorderRadius.all(42),
                alignment=ft.Alignment(0, 0),
                bgcolor=ft.Colors.with_opacity(0.16, ACCENT),
                border=ft.Border.all(1, ft.Colors.with_opacity(0.36, ACCENT)),
                shadow=ft.BoxShadow(
                    blur_radius=20, offset=ft.Offset(0, 0),
                    color=ft.Colors.with_opacity(0.18 if p["is_dark"] else 0.10, ACCENT),
                ),
                content=ft.Icon(ft.Icons.MUSIC_NOTE_ROUNDED, size=42, color=emblem_fg),
            ),
            ft.Text("正在等待声音" if running else "等待拨弦", size=11,
                    weight=ft.FontWeight.W_500, color=p["text_dim"], no_wrap=True),
        ],
    )


def _tone_fg(p: dict, tone: str) -> str:
    """状态字色：浅色主题下琥珀色要压深，才有足够对比度。"""
    if tone == ACCENT:
        return p["sel_text"]
    return WARN if p["is_dark"] else "#B45309"


def _feedback(p: dict, pitch: PitchState, tuner: TunerState, *,
              has_pitch: bool, running: bool, width: float) -> ft.Container:
    """状态胶囊：把「现在怎么样、下一步做什么」压成一行。"""
    target = tuner.locked if tuner.precise() else None

    if has_pitch:
        if pitch.in_tune:
            tone = ACCENT
            icon = ft.Icons.CHECK_CIRCLE_ROUNDED
            title = "已调准"
            detail = f"{pitch.note} · {pitch.cents:+.1f} 音分"
        elif pitch.cents > 0:
            tone = WARN
            icon = ft.Icons.ARROW_UPWARD_ROUNDED
            title = f"偏高 {abs(pitch.cents):.1f} 音分"
            detail = "拧松琴弦"
        else:
            tone = WARN
            icon = ft.Icons.ARROW_DOWNWARD_ROUNDED
            title = f"偏低 {abs(pitch.cents):.1f} 音分"
            detail = "拧紧琴弦"
        fg = _tone_fg(p, tone)
        bg = ft.Colors.with_opacity(0.12, tone)
        border = ft.Colors.with_opacity(0.32, tone)
    elif running:
        fg = p["sel_text"]
        icon = ft.Icons.GRAPHIC_EQ_ROUNDED
        title = "正在聆听"
        if target:
            detail = f"轻拨 {STRING_NO[target]} 弦 {target}"
        else:
            detail = "拨动任意一根琴弦"
        bg = ft.Colors.with_opacity(0.12, ACCENT)
        border = ft.Colors.with_opacity(0.30, ACCENT)
    else:
        fg = p["text_dim"]
        icon = ft.Icons.HEADPHONES_ROUNDED
        title = "准备就绪"
        if target:
            detail = f"开始后轻拨 {STRING_NO[target]} 弦 {target}"
        else:
            detail = "点击下方按钮开始调音"
        bg = p["track_bg"]
        border = p["surface_border"]

    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=9, horizontal=12),
        border_radius=ft.BorderRadius.all(16),
        bgcolor=bg,
        border=ft.Border.all(1, border),
        alignment=ft.Alignment(0, 0),
        content=ft.Row(
            spacing=6,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(icon, size=18, color=fg),
                ft.Text(title, size=14, weight=ft.FontWeight.W_700, color=fg, no_wrap=True),
                ft.Container(width=1, height=14,
                             bgcolor=ft.Colors.with_opacity(0.32, p["text_dim"])),
                ft.Text(detail, size=13, weight=ft.FontWeight.W_500,
                        color=p["text"] if (has_pitch or running) else p["text_dim"],
                        no_wrap=True),
            ],
        ),
    )


# ---------------------------------------------------------------------------
# 控制面板：模式分段控件 + 六弦选择卡片
# ---------------------------------------------------------------------------
def _controls_card(p: dict, tuner: TunerState, *, strings: dict[str, float],
                   active: str | None, width: float) -> ft.Container:
    inner_w = width - 28
    if tuner.precise() and tuner.locked:
        hint = "已锁定 · 点其他琴弦可切换"
    else:
        hint = "自动匹配 · 轻点可锁定"

    heading = ft.Row(
        width=inner_w,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Text("目标琴弦", size=12, weight=ft.FontWeight.W_600, color=p["text"]),
            ft.Text(hint, size=11, color=p["text_faint"], no_wrap=True),
        ],
    )

    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=14, horizontal=14),
        border_radius=ft.BorderRadius.all(CARD_RADIUS),
        bgcolor=p["surface"],
        border=ft.Border.all(1, p["surface_border"]),
        content=ft.Column(
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                mode_switch(p, mode=tuner.mode, on_pick=set_mode, width=inner_w),
                ft.Container(height=12),
                heading,
                ft.Container(height=8),
                string_picker(p, strings, STRING_NO, active=active,
                              on_pick=pick_string, width=inner_w),
            ],
        ),
    )
