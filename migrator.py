#!/usr/bin/env python3
"""
aviutl_alias_migrator.py
初代AviUtlのエイリアス(.exa / .exo)を、AviUtl2のエイリアス(.object)形式へ変換するツール。

- 標準ライブラリのみで動作 (Python 3.9+)
- 引数なしで起動すると簡易GUI、引数ありでCLIとして動作
- 変換できなかった/要確認の項目は「変換レポート」に出力する

使い方 (CLI):
    python aviutl_alias_migrator.py <入力ファイル or フォルダ> [...] -o <出力フォルダ>
    python aviutl_alias_migrator.py ./Alias -o ./Alias2 --map my_map.json
    python aviutl_alias_migrator.py ./Alias -o ./Alias2 --dry-run

対応表(JSON)の書式は --dump-map で出力できる。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ----------------------------------------------------------------------------
# 変換ルール (ここを編集 / --map で上書きして調整できる)
# ----------------------------------------------------------------------------
DEFAULT_MAP = {
    # 初代のエフェクト名 -> AviUtl2のエフェクト名 (同名なら書かなくてよい)
    "effect_names": {
        "標準再生": "音声再生",   # 実ファイルで確認済み
    },
    # エフェクトごとのキー名変換: {"エフェクト名(初代)": {"初代キー": "AviUtl2キー"}}
    "key_names": {
        "テキスト": {"text": "テキスト"},
        "スクリプト制御": {"text": "スクリプト"},
        "音声ファイル": {"file": "ファイル"},   # 実ファイルで確認済み
        "画像ファイル": {"file": "ファイル"},   # 実ファイルで確認済み
        "標準描画": {"回転": "Z軸回転", "blend": "合成モード"},   # 実ファイルで確認済み
        "図形": {"type": "図形の種類", "color": "色"},   # 実ファイルで確認済み
    },
    # 値の読み替え: {"エフェクト名(初代)": {"AviUtl2キー": {"初代の値": "AviUtl2の値"}}}
    # 表に無い値は、間違った値を出さないようにキーごと出力せず、警告する
    "value_maps": {
        # 図形の種類。初代とAviUtl2のプルダウンは0〜6が同じ並び（0=背景は実ファイルで確認済み）。
        # 初代の7「(ファイルから選択)」はAviUtl2に無い（7はハート）ため、対応表に入れず警告する
        "図形": {"図形の種類": {
            str(i): name for i, name in enumerate([
                "背景", "円", "四角形", "三角形", "五角形", "六角形", "星型",
            ])
        }},
        # 0,1は実ファイルで確認済み。2以降は、初代とAviUtl2のプルダウンの並びが同じことから連番で対応（未検証）
        "標準描画": {"合成モード": {
            str(i): name for i, name in enumerate([
                "通常", "加算", "減算", "乗算", "スクリーン", "オーバーレイ",
                "比較(明)", "比較(暗)", "輝度", "色差", "陰影", "明暗", "差分",
            ])
        }},
    },
    # ファイルパスが入っている項目 (初代のキー名 or AviUtl2のキー名)。存在確認の対象
    "path_keys": ["file", "ファイル"],
    # AviUtl2で廃止された項目 (出力しない): {"エフェクト名(初代)": ["初代キー", ...]}
    "drop_keys": {
        "音声ファイル": ["動画ファイルと連携"],
        "図形": ["name"],
    },
    # AviUtl2で新設された項目 (無ければ追加): {"エフェクト名(初代)": {"AviUtl2キー": "既定値"}}
    "add_keys": {
        "音声ファイル": {"トラック": "0"},
        "図形": {"角を丸くする": "0"},
        "画像ファイル": {"表示番号": "0,0,再生範囲,0", "再生速度": "100.00", "ループ再生": "0", "連番ファイル": "0"},
        "標準描画": {
            "Group": "1", "中心X": "0.00", "中心Y": "0.00", "中心Z": "0.00",
            "Group3": "1", "X軸回転": "0.00", "Y軸回転": "0.00", "Z軸回転": "0.00",
            "Group2": "1", "縦横比": "0.000", "合成モード": "通常",
        },
    },
    # 数値の桁数合わせ: {"エフェクト名(初代)": {"AviUtl2キー": "%.2f"}}
    "value_formats": {
        "音声ファイル": {"再生位置": "%.3f", "再生速度": "%.2f"},
        "標準再生": {"音量": "%.2f", "左右": "%.2f"},
        "フェード": {"イン": "%.2f", "アウト": "%.2f"},   # 実ファイルで確認済み
        "図形": {"縦横比": "%.2f"},
        "標準描画": {
            "X": "%.2f", "Y": "%.2f", "Z": "%.2f", "Z軸回転": "%.2f",
            "拡大率": "%.3f", "透明度": "%.2f",
        },
    },
    # 出力するキーの並び順: {"エフェクト名(初代)": ["AviUtl2キー", ...]}
    "key_order": {
        "音声ファイル": ["再生位置", "再生速度", "ファイル", "トラック", "ループ再生"],
        "標準再生": ["音量", "左右"],
        "図形": ["図形の種類", "サイズ", "縦横比", "ライン幅", "色", "角を丸くする"],
        "画像ファイル": ["ファイル", "表示番号", "再生速度", "ループ再生", "連番ファイル"],
        "標準描画": [
            "X", "Y", "Z", "Group", "中心X", "中心Y", "中心Z", "Group3",
            "X軸回転", "Y軸回転", "Z軸回転", "Group2", "拡大率", "縦横比", "透明度", "合成モード",
        ],
    },
    # 16進UTF-16LEとして格納されているテキスト系キー: {"エフェクト名(初代)": ["キー", ...]}
    "hex_text_keys": {
        "テキスト": ["text"],
        "スクリプト制御": ["text"],
    },
    # AviUtl2で廃止/仕様変更されたエフェクト (見つけたらレポートで警告)
    "deprecated_effects": [
        "ローテーション",
        "モーションブラー",
        "拡張色設定",
        "アニメーション効果",
    ],
}

COLOR_KEY_RE = re.compile(r"^(color|color2|color_yc|基準色)$")
HEX_PREFIX_RE = re.compile(r"^0x([0-9a-fA-F]{6})$")
SECTION_RE = re.compile(r"^\[(.+)\]\s*$")


# ----------------------------------------------------------------------------
# 読み込み
# ----------------------------------------------------------------------------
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


# ----------------------------------------------------------------------------
# 変換
# ----------------------------------------------------------------------------
@dataclass
class Report:
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)   # 見つからなかったファイル
    skipped: bool = False                              # 変換せずスキップしたか
    check_files: bool = True
    unverifiable_noted: bool = False


WIN_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]|^\\\\")


def check_path(value: str, report: Report, where: str) -> None:
    """ファイルパスの存在確認。見つからなければ report.missing に積む。"""
    v = value.strip()
    if not v:
        return  # 未指定は確認しない
    if os.name != "nt" and WIN_PATH_RE.match(v):
        # WindowsのパスをWindows以外で実行している場合は確認できない
        if not report.unverifiable_noted:
            report.notes.append("Windows以外で実行しているため、Windowsのパスの存在確認はできません（確認せずに変換します）")
            report.unverifiable_noted = True
        return
    if not Path(v).exists():
        report.missing.append(f"{where}: {v}")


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
            check_path(v, report, where)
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


# ----------------------------------------------------------------------------
# ファイル処理
# ----------------------------------------------------------------------------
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


def convert_file(src: Path, dst: Path | None, mp: dict, ml_style: str, check_files: bool = True) -> Report:
    report = Report(check_files=check_files)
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


def run_cli(args: argparse.Namespace) -> int:
    mp = load_map(args.map)
    inputs = collect_inputs(args.inputs)
    if not inputs:
        print("変換対象(.exa/.exo)がありません", file=sys.stderr)
        return 1

    out_root = Path(args.output) if args.output else None
    total_warn = 0
    skipped = 0
    for src, base in inputs:
        dst = None
        if out_root and not args.dry_run:
            dst = out_root / src.relative_to(base).with_suffix(".object")
        rep = convert_file(src, dst, mp, args.multiline, check_files=not args.no_check_files)
        if rep.skipped:
            mark = "SKIP"
            skipped += 1
            dst = None
        else:
            mark = "DRY" if args.dry_run or dst is None else "OK "
        print(f"[{mark}] {src}" + (f" -> {dst}" if dst else ""))
        for w in rep.warnings:
            print(f"    ! {w}")
        for n in rep.notes:
            print(f"    - {n}")
        total_warn += len(rep.warnings)
    print(f"\n{len(inputs)} 件処理 / 変換しなかったもの {skipped} 件 / 警告 {total_warn} 件")
    if total_warn:
        print("警告のあるファイルは、AviUtl2で読み込んで動作を確認してください。")
    return 0


# ----------------------------------------------------------------------------
# 簡易GUI
# ----------------------------------------------------------------------------
def run_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    root = tk.Tk()
    root.title("AviUtl エイリアス移行ツール (初代 → AviUtl2)")
    root.geometry("720x480")

    src_var, dst_var = tk.StringVar(), tk.StringVar()

    def row(label, var, chooser, r):
        tk.Label(root, text=label).grid(row=r, column=0, sticky="e", padx=6, pady=6)
        tk.Entry(root, textvariable=var, width=60).grid(row=r, column=1, padx=6)
        tk.Button(root, text="参照", command=lambda: var.set(chooser() or var.get())).grid(row=r, column=2, padx=6)

    row("初代のエイリアスフォルダ", src_var, filedialog.askdirectory, 0)
    row("出力先フォルダ", dst_var, filedialog.askdirectory, 1)
    log = scrolledtext.ScrolledText(root, height=20)
    log.grid(row=3, column=0, columnspan=3, sticky="nsew", padx=6, pady=6)
    root.grid_rowconfigure(3, weight=1)
    root.grid_columnconfigure(1, weight=1)

    def go():
        if not src_var.get() or not dst_var.get():
            messagebox.showwarning("入力不足", "入力元と出力先を指定してください")
            return
        mp = load_map(None)
        log.delete("1.0", "end")
        inputs = collect_inputs([src_var.get()])
        for src, base in inputs:
            dst = Path(dst_var.get()) / src.relative_to(base).with_suffix(".object")
            rep = convert_file(src, dst, mp, "continuation")
            if rep.skipped:
                log.insert("end", f"[変換しない] {src.name}\n")
            else:
                log.insert("end", f"{src.name} -> {dst.name}\n")
            for w in rep.warnings:
                log.insert("end", f"    ! {w}\n")
        log.insert("end", f"\n{len(inputs)} 件処理しました\n")

    tk.Button(root, text="変換開始", command=go).grid(row=2, column=1, pady=4)
    root.mainloop()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="初代AviUtlのエイリアス(.exa/.exo)をAviUtl2の.objectへ変換")
    ap.add_argument("inputs", nargs="*", help="入力ファイルまたはフォルダ")
    ap.add_argument("-o", "--output", help="出力フォルダ")
    ap.add_argument("--map", help="対応表JSON (エフェクト名・キー名の追加ルール)")
    ap.add_argument("--dump-map", action="store_true", help="デフォルトの対応表を表示して終了")
    ap.add_argument("--dry-run", action="store_true", help="書き出さずに変換可否だけ確認")
    ap.add_argument("--no-check-files", action="store_true", help="参照ファイルの存在確認をしない（見つからなくても変換する）")
    ap.add_argument(
        "--multiline",
        choices=["continuation", "escape", "raw"],
        default="continuation",
        help="複数行テキストの書き出し方式 (AviUtl2での正式仕様に合わせて切替)",
    )
    args = ap.parse_args()

    if args.dump_map:
        print(json.dumps(DEFAULT_MAP, ensure_ascii=False, indent=2))
        return 0
    if not args.inputs:
        return run_gui()
    return run_cli(args)


if __name__ == "__main__":
    sys.exit(main())