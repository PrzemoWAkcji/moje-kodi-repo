# -*- coding: utf-8 -*-
"""Wrapper komunikacji z Kodi JSON-RPC (ustawienia, dodatki, system)."""

from __future__ import annotations

import json
from typing import Any, Optional
import xbmc


def rpc_call(method: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Wykonuje synchroniczne zapytanie JSON-RPC do Kodi i zwraca odpowiedź jako dict."""
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    raw = xbmc.executeJSONRPC(json.dumps(payload))
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def get_setting(setting_id: str) -> Any:
    """Pobiera wartość ustawienia Kodi (np. filecache.memorysize)."""
    res = rpc_call("Settings.GetSettingValue", {"setting": setting_id})
    return res.get("result", {}).get("value")


def set_setting(setting_id: str, value: Any) -> bool:
    """Zapisuje wartość ustawienia Kodi przez JSON-RPC."""
    res = rpc_call("Settings.SetSettingValue", {"setting": setting_id, "value": value})
    return res.get("result") is True


def get_addons(addon_type: Optional[str] = None, enabled: Optional[bool] = None) -> list[dict[str, Any]]:
    """Zwraca listę zainstalowanych dodatków z ich metadanymi."""
    params: dict[str, Any] = {
        "properties": ["name", "version", "enabled", "path", "broken", "installed"]
    }
    if addon_type:
        params["type"] = addon_type
    if enabled is not None:
        params["enabled"] = enabled
    res = rpc_call("Addons.GetAddons", params)
    return res.get("result", {}).get("addons", [])


def set_addon_enabled(addon_id: str, enabled: bool) -> bool:
    """Włącza lub wyłącza dodatek w Kodi bez ręcznej edycji SQLite."""
    res = rpc_call("Addons.SetAddonEnabled", {"addonid": addon_id, "enabled": enabled})
    return res.get("result") == "OK"
