# ファイル処理: 対応表の読み込み、入力ファイルの収集、1ファイル単位の変換と書き出し。
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

from .converter import Report, convert_objects
from .parser import decode_bytes, parse_exa
from .rules import DEFAULT_MAP


def load_map(path: str | None) -> dict:
    mp = json.loads(json.dumps(DEFAULT_MAP))  # deep copy
    if path:
        user = json.loads(Path(path).read_text(encoding="utf-8"))
        for k, v in user.items():
            if isinstance(mp.get(k), dict) and isinstance(v, dict):
                if k == "key_names" or k == "hex_text_keys":
                    for eff, sub in v.items():
                        if isinstance(sub, dict):
                            mp[k].setdefault(eff, {}).update(sub)
                        else:
                            mp[k][eff] = sub
                else:
                    mp[k].update(v)
            else:
                mp[k] = v
    return mp


def remember_answers(ask: Callable[[str, str], object]) -> Callable[[str, str], object]:
    """同じファイルを何度も聞かないように、パスごとの回答を覚えておく。"""
    answers: dict[str, object] = {}

    def resolve(where: str, path: str) -> object:
        if path not in answers:
            answers[path] = ask(where, path)
        return answers[path]

    return resolve


def convert_file(
    src: Path, dst: Path | None, mp: dict, ml_style: str, check_files: bool = True,
    on_missing: Callable[[str, str], object] | None = None,
) -> Report:
    report = Report(check_files=check_files, on_missing=on_missing)
    raw = src.read_bytes()
    text = decode_bytes(raw, report.warnings)
    objects = parse_exa(text)
    if not objects:
        report.warnings.append("オブジェクトが見つかりませんでした（エイリアス形式ではない可能性）")
        return report
    out = convert_objects(objects, mp, report, ml_style)
    if report.missing:
        report.skipped = True
        for m in report.missing:
            report.warnings.append(f"ファイルが見つかりません: {m}")
        report.warnings.append("参照ファイルが無いため、このエイリアスは変換しませんでした")
        return report
    if dst is not None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(out, encoding="utf-8", newline="\n")
    return report


def collect_inputs(paths: list[str]) -> list[tuple[Path, Path]]:
    """(ファイル, 基準フォルダ) のリスト。フォルダ内の相対構造を保つため。"""
    found: list[tuple[Path, Path]] = []
    for p in map(Path, paths):
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.suffix.lower() in (".exa", ".exo"):
                    found.append((f, p))
        elif p.is_file():
            found.append((p, p.parent))
        else:
            print(f"[skip] 見つかりません: {p}", file=sys.stderr)
    return found