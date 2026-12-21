# 読み込み: 初代の .exa / .exo を解析して Obj / Effect のリストにする。
from __future__ import annotations

import re
from dataclasses import dataclass, field

SECTION_RE = re.compile(r"^\[(.+)\]\s*$")


@dataclass
class Effect:
    items: list[tuple[str, str]] = field(default_factory=list)

    def get(self, key: str) -> str | None:
        for k, v in self.items:
            if k == key:
                return v
        return None


@dataclass
class Obj:
    props: dict[str, str] = field(default_factory=dict)
    effects: list[Effect] = field(default_factory=list)


def decode_bytes(raw: bytes, warnings: list[str]) -> str:
    """初代はShift-JIS(cp932)。UTF-8で保存し直されたものにも一応対応する。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    try:
        return raw.decode("cp932")
    except UnicodeDecodeError:
        pass
    try:
        text = raw.decode("utf-8")
        warnings.append("Shift-JISで読めなかったためUTF-8として読み込みました")
        return text
    except UnicodeDecodeError:
        warnings.append("文字コードを判別できず、読めない文字を置換しました")
        return raw.decode("cp932", errors="replace")


def parse_exa(text: str) -> list[Obj]:
    """
    .exa / .exo を解析してオブジェクトのリストにする。
    対応するセクション名:
      [exedit] ... exoのヘッダ (無視)
      [Object] / [N]           ... オブジェクト本体
      [Object.M] / [N.M]       ... M番目のエフェクト
    """
    objects: dict[str, Obj] = {}
    order: list[str] = []
    effects: dict[tuple[str, int], Effect] = {}
    current: tuple[str, int | None] | None = None

    for line in text.splitlines():
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        m = SECTION_RE.match(line.strip())
        if m:
            name = m.group(1)
            if name.lower() == "exedit":
                current = None
                continue
            if "." in name:
                base, _, idx = name.rpartition(".")
                if idx.isdigit():
                    if base not in objects:
                        objects[base] = Obj()
                        order.append(base)
                    key = (base, int(idx))
                    if key not in effects:
                        effects[key] = Effect()
                    current = (base, int(idx))
                    continue
            if name not in objects:
                objects[name] = Obj()
                order.append(name)
            current = (name, None)
            continue

        if "=" not in line or current is None:
            continue
        k, _, v = line.partition("=")
        base, idx = current
        if idx is None:
            objects[base].props[k] = v
        else:
            effects[(base, idx)].items.append((k, v))

    result = []
    for base in order:
        obj = objects[base]
        idxs = sorted(i for (b, i) in effects if b == base)
        obj.effects = [effects[(base, i)] for i in idxs]
        result.append(obj)
    return result
