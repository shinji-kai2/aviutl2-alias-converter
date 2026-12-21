# コマンドライン: 引数の解析、CLIでの一括変換、GUIとの振り分け。

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .file_processing import collect_inputs, convert_file, load_map
from .gui import run_gui
from .rules import DEFAULT_MAP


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