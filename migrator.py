#!/usr/bin/env python3
"""
migrator.py
初代AviUtlのエイリアス(.exa / .exo)を、AviUtl2のエイリアス(.object)形式へ変換するツール。

- 標準ライブラリのみで動作 (Python 3.9+)
- 引数なしで起動すると簡易GUI、引数ありでCLIとして動作
- 変換できなかった/要確認の項目は「変換レポート」に出力する

使い方 (CLI):
    python migrator.py <入力ファイル or フォルダ> [...] -o <出力フォルダ>
    python migrator.py ./Alias -o ./Alias2 --map my_map.json
    python migrator.py ./Alias -o ./Alias2 --dry-run

対応表(JSON)の書式は --dump-map で出力できる。
"""

import sys

from components.cli import main

if __name__ == "__main__":
    sys.exit(main())