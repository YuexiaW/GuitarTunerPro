"""core.paths —— 应用数据目录的**兜底**实现

正式路径由 ``main()`` 用官方 ``ft.StoragePaths.get_application_support_directory()``
取到并注入给 ``services/library.py``（见 ``library.configure``）。这里只在拿不到
（web 模式不支持 StoragePaths、或 Service 调用失败）时兜底：

    FLET_APP_STORAGE_DATA → %APPDATA%/GuitarTuner（桌面）→ ~/.guitar_tuner

**只有曲库缓存（~85KB）用文件**：配置走 ``ft.SharedPreferences``、凭据走
``flet_secure_storage``，两者都不落文件。
"""

import os
from pathlib import Path


def data_dir() -> Path:
    """兜底数据目录（正常路径见模块注释）"""
    storage = os.environ.get("FLET_APP_STORAGE_DATA")
    if storage:
        return Path(storage)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "GuitarTuner"
    return Path.home() / ".guitar_tuner"


__all__ = ["data_dir"]
