#!/usr/bin/env python3
"""Retro Shelf: puts games on the drives and SD cards of Wii, GameCube,
PS2, N64 and Dreamcast loaders, with their info, art and themes, checked
against RetroAchievements.

Opens in its own window (pywebview: WebKit on a Mac, Edge WebView2 on
Windows). Without pywebview it opens in the browser, with a small window
to quit it.

    python3 retro_shelf.pyw            (--browser, --no-browser, --port N)
"""
import os
import sys
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from shelf import server  # noqa: E402


class Api:
    """What the page can ask of the window (window.pywebview.api)."""

    def __init__(self):
        self.window = None

    def pick_folder(self, start=""):
        import webview
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        start = start if start and os.path.isdir(start) else os.path.expanduser("~")
        r = self.window.create_file_dialog(kind, directory=start)
        if not r:
            return ""
        return r[0] if isinstance(r, (list, tuple)) else r

    def open_url(self, url):
        webbrowser.open(url)


def native(url):
    try:
        import webview
    except Exception:
        return False
    api = Api()
    try:
        api.window = webview.create_window("Retro Shelf", url, js_api=api, width=1200, height=880,
                                           min_size=(900, 640), background_color="#071627", text_select=True)

        def watch():
            server.QUIT.wait()
            try:
                api.window.destroy()
            except Exception:
                pass
        import threading
        threading.Thread(target=watch, daemon=True).start()
        webview.start(private_mode=False, storage_path=os.path.join(server.common.settings_dir(), "webview"))
        return True
    except Exception as e:
        print(f"no native window ({e}); using the browser", flush=True)
        return False


def browser(url, args):
    """Opens the page in the browser, with a small window to quit by."""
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


def main():
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1]) if "--port" in args else 18290
    httpd, port = server.serve(port)
    url = f"http://127.0.0.1:{port}/"
    print(f"Retro Shelf: {url}", flush=True)
    if "--browser" in args or "--no-browser" in args or not native(url):
        browser(url, args)
    server.common.JOB.cancel.set()


if __name__ == "__main__":
    main()
