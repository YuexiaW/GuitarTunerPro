"""services/credentials.py —— 凭据存储：只用官方 flet_secure_storage

**不自己维护 session.json / accounts.json**。凭据只进系统保管箱：

    Windows  → 凭据管理器 / DPAPI
    Android  → Keystore（AES-GCM，见下面的 AndroidOptions）
    iOS/macOS→ 钥匙串
    Linux    → libsecret
    Web      → 加密 IndexedDB

插件不可用（精简构建没带、Linux 缺 libsecret）时：读一律空（等于未登录）、
写只打日志。**宁可不持久化，也不把令牌落成明文文件。**

一条现实约束：SecureStorage 的方法是**协程**（内部 `_invoke_method` 要走客户端
往返），所以这一层对外也是协程：

    await bind(page)          main() 里调一次：挂服务 + 探活
    await read(name)          name -> dict（"session" / "settings"）
    await write(name, data)   整段覆盖写

值本身序列化成 JSON 字符串：保管箱只收 str，这是序列化格式，不是自建文件。
"""

import json

from core.constants import DEBUG


import flet_secure_storage as fss


_storage: fss.SecureStorage | None  = None                  # flet_secure_storage.SecureStorage 实例
_usable = False                  # 探活结果：True = 真的能用系统保管箱


def backend() -> str:
    """当前实际用的存储（「我的」页/调试日志用）"""
    return "系统安全存储" if _usable else "不可用（登录态不落盘）"


async def bind(page) -> bool:
    """main() 里调一次：构造 SecureStorage 服务并探活。返回是否可用。"""
    global _storage, _usable
    if fss is None:
        _log("没有 flet_secure_storage 扩展，登录态不会持久化")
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
            windows_options=fss.WindowsOptions(
                # 桌面用 Windows 自带的加密存储（DPAPI 受保护，与登录账户绑定）。
                # 本项目从没用过 3.x 那一代的旧格式（之前是自建 JSON），所以不做
                # 向后兼容：开着只会多一遍读旧文件的探测，key 里带 : / \ 之类还会报错。
                use_backward_compatibility=False,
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
        _log(f"系统安全存储不可用（{type(ex).__name__}: {ex}），登录态不会持久化")
    _log(f"凭据存储 = {backend()}")
    return _usable


async def read(name: str) -> dict:
    """读一个命名空间；不可用/读不到/坏了都返回空 dict（调用方当未登录处理）"""
    if not _usable:
        return {}
    try:
        raw = await _storage.get(name)
    except Exception as ex:
        _log(f"读安全存储失败（{type(ex).__name__}: {ex}）")
        return {}
    return _parse(raw)


async def write(name: str, payload: dict) -> bool:
    """整段覆盖写。返回是否真的存下来了（False = 本次有效、重启后失效）。"""
    if not _usable:
        _log(f"安全存储不可用，{name} 不落盘")
        return False
    try:
        await _storage.set(name, json.dumps(payload, ensure_ascii=False))
        return True
    except Exception as ex:
        _log(f"写安全存储失败（{type(ex).__name__}: {ex}）")
        return False


async def remove(name: str) -> None:
    """删掉一个命名空间（登出时用；不可用就什么都不做）"""
    if not _usable:
        return
    try:
        await _storage.remove(name)
    except Exception as ex:
        _log(f"删安全存储失败（{type(ex).__name__}: {ex}）")


# ============================================================
# 内部
# ============================================================
def _parse(raw) -> dict:
    """保管箱里放的是 JSON 字符串；坏数据一律当空"""
    if not isinstance(raw, str) or not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _log(text: str):
    if DEBUG:
        # 启动诊断：一眼看出这次跑的是保管箱还是内存态
        print(f"[cred] {text}", flush=True)
