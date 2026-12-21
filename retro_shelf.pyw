#!/usr/bin/env python3
"""Retro Shelf: puts games on the drives and SD cards of Wii, GameCube,
PS2, N64 and Dreamcast loaders, checked against RetroAchievements.

Starts the page's server on this computer and opens the page in the
browser. A small window stays open while it runs: close it to quit.

    python3 retro_shelf.pyw            (--no-browser, --port N)
"""
import os
import sys
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from shelf import server  # noqa: E402


def main():
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1]) if "--port" in args else 18290
    httpd, port = server.serve(port)
    url = f"http://127.0.0.1:{port}/"
    print(f"Retro Shelf: {url}", flush=True)
    if "--no-browser" not in args:
        webbrowser.open(url)
    try:
        if "--no-window" in args:
            raise ImportError
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        try:
            server.QUIT.wait()
        except KeyboardInterrupt:
            pass
        return
    root = tk.Tk()
    root.title("Retro Shelf")
    root.resizable(False, False)
    f = ttk.Frame(root, padding=16)
    f.pack()
    ttk.Label(f, text="Retro Shelf is running.", font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
    ttk.Label(f, text="It works in your browser. Close this window to quit.").pack(anchor="w", pady=(4, 12))
    row = ttk.Frame(f)
    row.pack(anchor="w")
    ttk.Button(row, text="Open Retro Shelf", command=lambda: webbrowser.open(url)).pack(side="left")
    ttk.Button(row, text="Quit", command=root.destroy).pack(side="left", padx=(8, 0))

    def poll():
        if server.QUIT.is_set():
            root.destroy()
        else:
            root.after(500, poll)
    root.after(500, poll)
    root.mainloop()
    server.common.JOB.cancel.set()


if __name__ == "__main__":
    main()
