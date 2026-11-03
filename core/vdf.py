"""Minimal parsers for Valve's KeyValues formats (text and binary VDF)."""

from __future__ import annotations

import re
import struct
from typing import Any

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_text_vdf(text: str) -> dict[str, Any]:
    """Parse text VDF (libraryfolders.vdf, appmanifest_*.acf) into nested dicts."""
    root: dict[str, Any] = {}
    stack = [root]
    pending_key: str | None = None
    for m in _TOKEN.finditer(text):
        quoted, brace = m.group(1), m.group(2)
        if brace == "{":
            new: dict[str, Any] = {}
            stack[-1][pending_key or ""] = new
            stack.append(new)
            pending_key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            pending_key = None
        elif pending_key is None:
            pending_key = quoted.replace('\\"', '"').replace("\\\\", "\\")
        else:
            stack[-1][pending_key] = quoted.replace('\\"', '"').replace("\\\\", "\\")
            pending_key = None
    return root


def parse_binary_vdf(data: bytes) -> dict[str, Any]:
    """Parse binary VDF (userdata/*/config/shortcuts.vdf)."""
    pos = 0

    def read_cstr() -> str:
        nonlocal pos
        end = data.index(b"\x00", pos)
        s = data[pos:end].decode("utf-8", errors="replace")
        pos = end + 1
        return s

    def read_map() -> dict[str, Any]:
        nonlocal pos
        result: dict[str, Any] = {}
        while pos < len(data):
            t = data[pos]
            pos += 1
            if t == 0x08:
                return result
            key = read_cstr()
            if t == 0x00:
                result[key] = read_map()
            elif t == 0x01:
                result[key] = read_cstr()
            elif t == 0x02:
                result[key] = struct.unpack_from("<i", data, pos)[0]
                pos += 4
            elif t == 0x07:
                result[key] = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            elif t == 0x03:
                result[key] = struct.unpack_from("<f", data, pos)[0]
                pos += 4
            else:
                raise ValueError(f"Unknown binary VDF type 0x{t:02x} at {pos - 1}")
        return result

    return read_map()
