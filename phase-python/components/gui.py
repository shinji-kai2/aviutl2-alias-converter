# 簡易GUI (tkinter)。引数なしで起動したときに使われる。
from __future__ import annotations

from pathlib import Path

from .file_processing import collect_inputs, convert_file, load_map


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
