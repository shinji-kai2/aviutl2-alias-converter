# コマンドライン: 引数の解析、CLIでの一括変換、GUIとの振り分け。

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .converter import IGNORE
from .file_processing import collect_inputs, convert_file, load_map, remember_answers
from .gui import run_gui
from .rules import DEFAULT_MAP


def ask_missing(where: str, path: str) -> object:
    """見つからないファイルをどうするか、端末で尋ねる。"""
    print(f"\nファイルが見つかりません ({where}): {path}")
    while True:
        try:
            ans = input("新しいパスを入力 / i=無視して変換 / s(Enter)=変換しない > ")
        except EOFError:
            return None
        ans = ans.strip().strip('"').strip("'")  # ドラッグ&ドロップで付く引用符を外す
        if ans.lower() in ("", "s"):
            return None
        if ans.lower() == "i":
            return IGNORE
        new = Path(ans).expanduser()
        if new.is_file():
            return str(new.absolute())
        print(f"そのファイルはありません: {ans}")


def run_cli(args: argparse.Namespace) -> int:
    mp = load_map(args.map)
    inputs = collect_inputs(args.inputs)
    if not inputs:
        print("変換対象(.exa/.exo)がありません", file=sys.stderr)
        return 1

    out_root = Path(args.output) if args.output else None
    total_warn = 0
    skipped = 0
    # 対話できないとき(自動実行など)と --dry-run では尋ねない
    on_missing = None
    if not args.dry_run and sys.stdin is not None and sys.stdin.isatty():
        on_missing = remember_answers(ask_missing)
    for src, base in inputs:
        dst = None
        if out_root and not args.dry_run:
            dst = out_root / src.relative_to(base).with_suffix(".object")
        rep = convert_file(src, dst, mp, args.multiline, check_files=not args.no_check_files, on_missing=on_missing)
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