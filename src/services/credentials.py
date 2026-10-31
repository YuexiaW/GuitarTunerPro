"""services/credentials.py —— 凭据存储：系统安全存储优先，退回本机 JSON

账号表（用户名 + 盐 + PBKDF2 摘要）和登录态都算凭据，优先交给系统保管箱：
    Windows 凭据管理器 / Android Keystore / iOS·macOS 钥匙串 / Linux libsecret / Web 加密 IndexedDB

一个现实约束：`flet_secure_storage` 是**原生插件**。实测 `flet run` 的桌面客户端也带它
（Windows 走凭据管理器，backend() 会打印「系统安全存储」）；只有插件不可用的平台
（例如 Linux 缺 libsecret、或某个精简构建没带上）才会自动退回本机 JSON ——
退回时内容仍是哈希、不是明文密码。
两条路对外是同一套接口，都是协程 —— 系统保管箱的 API 天生异步：

    await bind(page)          main() 里调一次：挂服务 + 探活（探不通就退回文件）
    await read(name)          name -> dict（"accounts" / "session"）
    await write(name, data)   整段覆盖写

安全存储真的可用时**不碰磁盘**；从 JSON 版本升上来的老数据，第一次 read 时会自动搬进保管箱。
"""

import json
from pathlib import Path

from core.constants import DEBUG
from models.settings import data_dir

try:
    import flet_secure_storage as fss
except ImportError:              # 没装扩展（或打包时没带上）：直接走文件
    fss = None

_storage = None                  # flet_secure_storage.SecureStorage 实例
_usable = False                  # 探活结果：True = 真的能用系统保管箱


def backend() -> str:
    """当前实际用的存储（「我的」页/调试日志用）"""
    return "系统安全存储" if _usable else "本机 JSON 文件"


async def bind(page) -> bool:
    """main() 里调一次：构造 SecureStorage 服务并探活。返回是否走系统安全存储。"""
    global _storage, _usable
    if fss is None:
        _log("没有 flet_secure_storage 扩展，改用本机 JSON")
        return False
    if _storage is not None:                 # 已经绑过（热重载时 main 会再跑一次）
        return _usable
    try:
        _storage = fss.SecureStorage(
            android_options=fss.AndroidOptions(
                # 换算法/读不出来时自愈：凭据而已，坏了就重置，别让 App 起不来
                reset_on_error=True,
                migrate_on_algorithm_change=True,
                # 不强制生物识别：为读一个昵称按指纹不值当（要更严就改这一行）
                enforce_biometrics=False,
                key_cipher_algorithm=fss.KeyCipherAlgorithm.AES_GCM_NO_PADDING,
                storage_cipher_algorithm=fss.StorageCipherAlgorithm.AES_GCM_NO_PADDING,
            ),
        )
        # Service 在 page 上下文里构造会自动注册；不在上下文里构造时用公开列表兜底
        if not any(s is _storage for s in page.services):
            page.services.append(_storage)
        # get_availability() 只有 Apple 平台给真实结果（其它平台返回 None），
        # 所以拿一次读操作当探针：抛异常 = 客户端没带这个插件。
        await _storage.contains_key("__probe__")
        _usable = True
    except Exception as ex:
        _storage, _usable = None, False
        _log(f"系统安全存储不可用（{type(ex).__name__}: {ex}），改用本机 JSON")
    _log(f"凭据存储 = {backend()}")
    return _usable


async def read(name: str) -> dict:
    """读一个命名空间；读不到/坏了都返回空 dict（调用方自己当空表处理）"""
    if _usable:
        payload = await _secure_read(name)
        if payload:
            return payload
        legacy = _read_file(name)        # 从 JSON 版本升上来的老账号：搬进保管箱
        if legacy:
            await write(name, legacy)
        return legacy
    return _read_file(name)


async def write(name: str, payload: dict):
    """整段覆盖写（表很小，不做增量）。写失败只影响持久化，不影响本次使用。"""
    if _usable:
        try:
            await _storage.set(name, json.dumps(payload, ensure_ascii=False))
            return
        except Exception as ex:
            _log(f"写安全存储失败（{type(ex).__name__}: {ex}），落到文件")
    _write_file(name, payload)


# ============================================================
# 内部
# ============================================================
async def _secure_read(name: str) -> dict:
    try:
        raw = await _storage.get(name)
    except Exception as ex:
        _log(f"读安全存储失败（{type(ex).__name__}: {ex}）")
        return {}
    return _parse(raw)


def _parse(raw) -> dict:
    """保管箱里放的是 JSON 字符串；坏数据一律当空"""
    if not isinstance(raw, str) or not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _path(name: str) -> Path:
    return data_dir() / f"{name}.json"


def _read_file(name: str) -> dict:
    try:
        return _parse(_path(name).read_text(encoding="utf-8"))
    except OSError:
        return {}


def _write_file(name: str, payload: dict):
    try:
        path = _path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _log(text: str):
    if DEBUG:
        # 启动诊断：一眼看出这次跑的是保管箱还是文件
        print(f"[cred] {text}", flush=True)
