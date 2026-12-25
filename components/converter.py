# 変換: 解析済みのオブジェクトを AviUtl2 の .object 形式のテキストへ変換する。

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .parser import Effect, Obj
from .rules import COLOR_KEY_RE, HEX_PREFIX_RE


IGNORE = object()   # on_missing の戻り値: 元のパスのまま変換する


@dataclass
class Report:
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)   # 見つからなかったファイル
    skipped: bool = False                              # 変換せずスキップしたか
    check_files: bool = True
    unverifiable_noted: bool = False
    # 見つからないファイルの扱いを問い合わせる関数 (場所, パス) -> IGNORE / 新しいパス / None(変換しない)
    on_missing: Callable[[str, str], object] | None = None


WIN_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]|^\\\\")


def check_path(value: str, report: Report, where: str) -> str:
    """
    ファイルパスの存在確認。出力に使うパスを返す。
    見つからず、無視も指定し直しもされなければ report.missing に積む。
    """
    v = value.strip()
    if not v:
        return value  # 未指定は確認しない
    if os.name != "nt" and WIN_PATH_RE.match(v):
        # WindowsのパスをWindows以外で実行している場合は確認できない
        if not report.unverifiable_noted:
            report.notes.append("Windows以外で実行しているため、Windowsのパスの存在確認はできません（確認せずに変換します）")
            report.unverifiable_noted = True
        return value
    if Path(v).exists():
        return value

    # 変換しないことが決まったエイリアスでは、それ以上問い合わせない
    if report.on_missing is not None and not report.missing:
        answer = report.on_missing(where, v)
        if answer is IGNORE:
            report.warnings.append(f"{where}: ファイルが見つかりませんが、元のパスのまま変換します: {v}")
            return value
        if answer is not None:
            report.notes.append(f"{where}: ファイルを指定し直しました: {v} -> {answer}")
            return str(answer)
    report.missing.append(f"{where}: {v}")
    return value


def decode_hex_text(value: str, report: Report, where: str) -> str:
    """UTF-16LEの16進文字列 -> 文字列。先頭のNUL以降は捨てる。"""
    value = value.strip()
    try:
        data = bytes.fromhex(value)
    except ValueError:
        report.warnings.append(f"{where}: 16進テキストとして読めなかったため、そのまま出力しました")
        return value
    s = data.decode("utf-16le", errors="replace")
    return s.split("\x00", 1)[0]


def escape_multiline(s: str, style: str) -> str:
    """改行を含む値の書き出し。形式は未確認のため切り替え可能にしてある。"""
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in s:
        return s
    if style == "continuation":      # 行末の \ で継続
        return s.replace("\n", "\\\n")
    if style == "escape":            # 文字列としての \n
        return s.replace("\n", "\\n")
    return s


def convert_effect(eff: Effect, mp: dict, report: Report, where: str, ml_style: str) -> list[tuple[str, str]]:
    old_name = eff.get("_name") or ""
    if not old_name:
        report.warnings.append(f"{where}: _name がないエフェクトをスキップしました")
        return []

    new_name = mp["effect_names"].get(old_name, old_name)
    if old_name in mp["deprecated_effects"]:
        report.warnings.append(f"{where}: 「{old_name}」はAviUtl2で廃止/仕様変更されています。手動確認してください")

    key_map = mp["key_names"].get(old_name, {})
    hex_keys = set(mp["hex_text_keys"].get(old_name, []))

    out: list[tuple[str, str]] = [("effect.name", new_name)]
    for k, v in eff.items:
        if k == "_name":
            continue
        if k == "_disable":
            report.warnings.append(f"{where}: _disable（効果の無効化）は変換未対応です")
            continue
        if k in hex_keys:
            v = escape_multiline(decode_hex_text(v, report, f"{where}.{k}"), ml_style)
        elif COLOR_KEY_RE.match(k):
            m = HEX_PREFIX_RE.match(v.strip())
            if m:
                v = m.group(1)
        if k in mp.get("drop_keys", {}).get(old_name, []):
            continue
        new_k = key_map.get(k, k)
        vmap = mp.get("value_maps", {}).get(old_name, {}).get(new_k)
        if vmap is not None:
            if v in vmap:
                v = vmap[v]
            else:
                report.warnings.append(
                    f"{where}: {new_k}={v} の読み替えが未登録のため、この項目は出力しませんでした（既定値になります）"
                )
                continue
        if report.check_files and (k in mp.get("path_keys", []) or new_k in mp.get("path_keys", [])):
            v = check_path(v, report, where)
        out.append((new_k, v))

    # 数値の桁数合わせ (単純な数値のみ。"0.0,100.0,..." のような移動指定は触らない)
    for i, (k, v) in enumerate(out):
        fmt = mp.get("value_formats", {}).get(old_name, {}).get(k)
        if fmt:
            try:
                out[i] = (k, fmt % float(v))
            except ValueError:
                pass

    # AviUtl2で新設された項目を補う
    present = {k for k, _ in out}
    for k, v in mp.get("add_keys", {}).get(old_name, {}).items():
        if k not in present:
            out.append((k, v))

    # 並び順をAviUtl2の実ファイルに揃える (指定の無いキーは後ろ)
    order = mp.get("key_order", {}).get(old_name)
    if order:
        head, body = out[:1], out[1:]
        body.sort(key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order))
        out = head + body
    return out


def convert_objects(objects: list[Obj], mp: dict, report: Report, ml_style: str) -> str:
    lines: list[str] = []
    if len(objects) > 1:
        report.warnings.append(
            "複数オブジェクトのエイリアスです。AviUtl2の複数オブジェクト形式の見出しは未確認のため、"
            "[Object1] [Object1.0] のように出力しています。AviUtl2で作った複数オブジェクトのエイリアスと見比べてください"
        )
    for n, obj in enumerate(objects):
        where = f"オブジェクト{n}"
        p = obj.props
        # 単一オブジェクトは実ファイルで確認済みの [Object] / [Object.N] 形式
        sec = "Object" if n == 0 else f"Object{n}"
        lines.append(f"[{sec}]")

        # レイヤー / フレーム範囲 (exoは1始まり、AviUtl2は0始まり)
        if "layer" in p and p["layer"].isdigit():
            lines.append(f"layer={int(p['layer']) - 1}")
        if "start" in p and "end" in p and p["start"].isdigit() and p["end"].isdigit():
            lines.append(f"frame={int(p['start']) - 1},{int(p['end']) - 1}")
        elif "length" in p and p["length"].isdigit():
            lines.append(f"frame=0,{int(p['length']) - 1}")
        else:
            report.notes.append(f"{where}: 長さ情報が無いため frame を出力していません")

        for i, eff in enumerate(obj.effects):
            conv = convert_effect(eff, mp, report, f"{where}.{i}", ml_style)
            if not conv:
                continue
            lines.append(f"[{sec}.{i}]")
            lines.extend(f"{k}={v}" for k, v in conv)

    return "\n".join(lines) + "\n"