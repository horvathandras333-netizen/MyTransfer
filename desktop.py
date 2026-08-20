"""Basic Windows desktop interface for MyTransfer with automatic public links."""

from __future__ import annotations

import re
import secrets
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from werkzeug.serving import make_server

import app as transfer

TUNNEL_URL_PATTERN = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)
TUNNEL_BINARY = transfer.RESOURCE_DIR / "vendor" / "cloudflared.exe"
APP_ICON = transfer.RESOURCE_DIR / "static" / "icon.ico"


def apply_window_icon(window: tk.Misc) -> None:
    """Title-bar and taskbar icon; harmless to skip if the file is missing."""
    try:
        window.iconbitmap(default=str(APP_ICON))
    except tk.TclError:
        pass


class TransferServer(threading.Thread):
    def __init__(self, port: int) -> None:
        super().__init__(daemon=True)
        self.server = make_server("0.0.0.0", port, transfer.app)
        self.port = self.server.server_port

    def run(self) -> None:
        self.server.serve_forever()

    def stop(self) -> None:
        self.server.shutdown()


class QuickTunnel:
    """Runs Cloudflare's temporary tunnel and captures its generated URL."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.process: subprocess.Popen[str] | None = None
        self.url: str | None = None
        self.lines: deque[str] = deque(maxlen=12)
        self.ready = threading.Event()

    @staticmethod
    def extract_url(line: str) -> str | None:
        match = TUNNEL_URL_PATTERN.search(line)
        return match.group(0) if match else None

    def start(self) -> None:
        if not TUNNEL_BINARY.is_file():
            raise FileNotFoundError("The bundled Cloudflare Tunnel component is missing.")
        startup = subprocess.STARTUPINFO() if sys.platform == "win32" else None
        if startup:
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        self.process = subprocess.Popen(
            [str(TUNNEL_BINARY), "tunnel", "--url", f"http://127.0.0.1:{self.port}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startup,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        threading.Thread(target=self._read_output, daemon=True).start()

    def _read_output(self) -> None:
        if not self.process or not self.process.stdout:
            return
        for line in self.process.stdout:
            self.lines.append(line.strip())
            url = self.extract_url(line)
            if url:
                self.url = url
                self.ready.set()

    def wait_for_url(self, timeout: float = 35) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.url:
                return self.url
            if self.process and self.process.poll() is not None:
                break
            self.ready.wait(timeout=0.2)
        details = "\n".join(self.lines) or "Cloudflare Tunnel did not return a URL."
        raise RuntimeError(details)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()


class MyTransferGUI:
    def __init__(self, root: tk.Tk, server: TransferServer, tunnel: QuickTunnel) -> None:
        self.root = root
        self.server = server
        self.tunnel = tunnel
        self.file_path = tk.StringVar()
        self.expiry = tk.StringVar(value="7d")
        self.public_url = tk.StringVar()
        self.status = tk.StringVar(value="Creating your public sharing address…")
        self.connection_state = tk.StringVar(value="●  Setting up secure connection")

        root.title("MyTransfer")
        apply_window_icon(root)
        root.minsize(900, 620)
        root.geometry("1060x720")
        root.configure(bg="#f5f5f5")
        root.protocol("WM_DELETE_WINDOW", self.close)

        # Keep the warm MyTransfer accent, but use Windows 11's calmer spacing,
        # rounded controls, and layered neutral surfaces throughout the window.
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background="#f5f5f5")
        style.configure("App.TFrame", background="#f5f5f5")
        style.configure("Surface.TFrame", background="#ffffff")
        style.configure("TLabel", background="#f5f5f5", foreground="#1f1f1f", font=("Segoe UI", 10))
        style.configure("Surface.TLabel", background="#ffffff", foreground="#1f1f1f", font=("Segoe UI", 10))
        style.configure("Title.TLabel", background="#f5f5f5", foreground="#1f1f1f", font=("Segoe UI Semibold", 20))
        style.configure("Section.TLabel", background="#ffffff", foreground="#1f1f1f", font=("Segoe UI Semibold", 15))
        style.configure("Body.TLabel", background="#ffffff", foreground="#1f1f1f", font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background="#ffffff", foreground="#616161", font=("Segoe UI", 9))
        style.configure("Header.TLabel", background="#f5f5f5", foreground="#1f1f1f", font=("Segoe UI Semibold", 10))
        style.configure("Caption.TLabel", background="#ffffff", foreground="#767676", font=("Segoe UI", 9))
        style.configure("InfoStatus.TLabel", background="#edf4fc", foreground="#165a96", font=("Segoe UI", 9))
        style.configure("SuccessStatus.TLabel", background="#e8f3ec", foreground="#246b42", font=("Segoe UI", 9))
        style.configure("ErrorStatus.TLabel", background="#fdecea", foreground="#a4262c", font=("Segoe UI", 9))
        style.configure("TButton", padding=(14, 8), background="#ffffff", foreground="#1f1f1f", bordercolor="#d1d1d1", lightcolor="#ffffff", darkcolor="#d1d1d1", font=("Segoe UI Semibold", 9))
        style.map("TButton", background=[("active", "#f0f0f0"), ("pressed", "#e5e5e5")], bordercolor=[("focus", "#8f8f8f")])
        style.configure("Primary.TButton", padding=(16, 9), background="#ec3013", foreground="#ffffff", bordercolor="#ec3013", lightcolor="#ec3013", darkcolor="#ec3013")
        style.map("Primary.TButton", background=[("active", "#c6240d"), ("pressed", "#ae1800")], bordercolor=[("focus", "#ae1800")])
        style.configure("Danger.TButton", foreground="#ae1800")
        style.configure("TEntry", padding=(10, 8), fieldbackground="#ffffff", foreground="#1f1f1f", bordercolor="#d1d1d1", lightcolor="#d1d1d1", darkcolor="#d1d1d1")
        style.map("TEntry", bordercolor=[("focus", "#ec3013")])
        style.configure("TRadiobutton", background="#ffffff", foreground="#1f1f1f", font=("Segoe UI", 9), padding=(0, 2))
        style.map("TRadiobutton", background=[("active", "#ffffff")])
        style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff", foreground="#1f1f1f", rowheight=42, borderwidth=0, relief="flat", font=("Segoe UI", 9))
        style.configure("Treeview.Heading", padding=(12, 10), background="#f8f8f8", foreground="#616161", font=("Segoe UI Semibold", 9), relief="flat")
        style.map("Treeview", background=[("selected", "#fff0ed")], foreground=[("selected", "#8f1d0a")])
        style.map("Treeview.Heading", background=[("active", "#f0f0f0")])

        container = ttk.Frame(root, style="App.TFrame", padding=(28, 24, 28, 20))
        container.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(3, weight=1)

        header = ttk.Frame(container, style="App.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 20))
        header.columnconfigure(1, weight=1)
        brand = ttk.Frame(header, style="App.TFrame")
        brand.grid(row=0, column=0, sticky="w")
        tk.Label(brand, text="↔", bg="#ec3013", fg="#ffffff", font=("Segoe UI Symbol", 15, "bold"), width=2, height=1).grid(row=0, column=0, rowspan=2, padx=(0, 10))
        ttk.Label(brand, text="MyTransfer", style="Title.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Label(brand, text="Secure file delivery from your computer", style="Header.TLabel").grid(row=1, column=1, sticky="w")
        self.connection_label = ttk.Label(header, textvariable=self.connection_state, style="Header.TLabel", foreground="#616161")
        self.connection_label.grid(row=0, column=2, rowspan=2, sticky="e")

        create_card = ttk.Frame(container, style="Surface.TFrame", padding=22)
        create_card.grid(row=1, column=0, sticky="ew")
        create_card.columnconfigure(1, weight=1)
        ttk.Label(create_card, text="Create a secure link", style="Section.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(create_card, text="Select a file, set its lifetime, then share a private download link.", style="Muted.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(3, 18))

        ttk.Label(create_card, text="File", style="Body.TLabel").grid(row=2, column=0, sticky="w", padx=(0, 12))
        ttk.Entry(create_card, textvariable=self.file_path, state="readonly").grid(row=2, column=1, sticky="ew")
        ttk.Button(create_card, text="Browse files", command=self.choose_file).grid(row=2, column=2, sticky="e", padx=(10, 0))

        expiry_row = ttk.Frame(create_card, style="Surface.TFrame")
        expiry_row.grid(row=3, column=1, sticky="w", pady=(16, 0))
        ttk.Label(create_card, text="Link expires", style="Body.TLabel").grid(row=3, column=0, sticky="w")
        ttk.Radiobutton(expiry_row, text="3 days", variable=self.expiry, value="3d").grid(row=0, column=0, padx=(0, 20))
        ttk.Radiobutton(expiry_row, text="7 days", variable=self.expiry, value="7d").grid(row=0, column=1)
        ttk.Button(create_card, text="Create link", command=self.create_share, style="Primary.TButton").grid(row=3, column=2, sticky="e", pady=(12, 0))

        connection_card = ttk.Frame(container, style="Surface.TFrame", padding=(22, 16))
        connection_card.grid(row=2, column=0, sticky="ew", pady=(14, 16))
        connection_card.columnconfigure(1, weight=1)
        ttk.Label(connection_card, text="Public address", style="Body.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 16))
        ttk.Entry(connection_card, textvariable=self.public_url, state="readonly").grid(row=0, column=1, sticky="ew")
        ttk.Label(connection_card, text="This temporary address stays active while MyTransfer is open.", style="Caption.TLabel").grid(row=1, column=1, sticky="w", pady=(7, 0))

        shares_frame = ttk.Frame(container, style="Surface.TFrame", padding=(22, 18, 22, 16))
        shares_frame.grid(row=3, column=0, sticky="nsew")
        shares_frame.columnconfigure(0, weight=1)
        shares_frame.rowconfigure(2, weight=1)
        shares_header = ttk.Frame(shares_frame, style="Surface.TFrame")
        shares_header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        shares_header.columnconfigure(0, weight=1)
        ttk.Label(shares_header, text="Your shared files", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(shares_header, text="Refresh", command=self.refresh).grid(row=0, column=1, sticky="e")
        ttk.Label(shares_frame, text="Select a file to copy its link or revoke access.", style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))

        self.tree = ttk.Treeview(shares_frame, columns=("file", "expires", "downloads", "size"), show="headings", selectmode="browse")
        for column, label, width in (("file", "File name", 370), ("expires", "Expires", 205), ("downloads", "Downloads", 95), ("size", "Size", 90)):
            self.tree.heading(column, text=label)
            self.tree.column(column, width=width, minwidth=70, anchor="w" if column == "file" else "center")
        self.tree.grid(row=2, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(shares_frame, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=2, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)

        actions = ttk.Frame(shares_frame, style="Surface.TFrame")
        actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(actions, text="Copy selected link", command=self.copy_selected).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(actions, text="Revoke selected", command=self.revoke_selected, style="Danger.TButton").grid(row=0, column=1)

        self.status_label = ttk.Label(container, textvariable=self.status, style="InfoStatus.TLabel", wraplength=900, padding=(12, 8))
        self.status_label.grid(row=4, column=0, sticky="ew", pady=(14, 0))
        self.refresh()
        threading.Thread(target=self.await_public_url, daemon=True).start()

    def await_public_url(self) -> None:
        try:
            url = self.tunnel.wait_for_url()
        except RuntimeError as error:
            details = str(error)
            self.root.after(0, lambda: self.tunnel_failed(details))
            return
        self.root.after(0, lambda: self.tunnel_ready(url))

    def tunnel_ready(self, url: str) -> None:
        self.public_url.set(url)
        self.connection_state.set("●  Secure connection ready")
        self.connection_label.configure(foreground="#246b42")
        self.set_status("Public address ready. New links will work for anyone you send them to (allow a few seconds for first-time DNS setup).", "SuccessStatus.TLabel")

    def tunnel_failed(self, details: str) -> None:
        self.connection_state.set("●  Connection unavailable")
        self.connection_label.configure(foreground="#a4262c")
        self.set_status("Could not create a public address. Check your internet connection and restart MyTransfer.", "ErrorStatus.TLabel")
        messagebox.showerror("Public address unavailable", f"MyTransfer could not create a Cloudflare Tunnel.\n\n{details}")

    def set_status(self, message: str, style: str = "InfoStatus.TLabel") -> None:
        self.status.set(message)
        self.status_label.configure(style=style)

    def choose_file(self) -> None:
        chosen = filedialog.askopenfilename(title="Choose a file to share")
        if chosen:
            self.file_path.set(chosen)

    def link_for(self, share: dict) -> str:
        base = self.public_url.get().rstrip("/")
        if not base:
            raise ValueError("Your public address is still being created. Please wait a moment.")
        return f"{base}/download/{share['token']}"

    def create_share(self) -> None:
        chosen = Path(self.file_path.get())
        if not chosen.is_file():
            messagebox.showerror("Choose a file", "Choose a file before creating a link.")
            return
        if not self.public_url.get():
            messagebox.showerror("Public address not ready", "Your public address is still being created. Please wait a moment.")
            return
        try:
            share = transfer.create_share_from_path(chosen, self.expiry.get())
            link = self.link_for(share)
        except (OSError, ValueError, transfer.ShareDatabaseError) as error:
            messagebox.showerror("Could not create link", str(error))
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(link)
        self.set_status(f"Public link created and copied: {link}", "SuccessStatus.TLabel")
        self.file_path.set("")
        self.refresh()

    def selected_share(self) -> dict | None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Select a share", "Select a share from the list first.")
            return None
        try:
            return next((share for share in transfer.load_shares() if share["id"] == selection[0]), None)
        except transfer.ShareDatabaseError as error:
            self.set_status("Share library is unavailable. Existing files were not changed.", "ErrorStatus.TLabel")
            messagebox.showerror("Share library unavailable", str(error))
            return None

    def copy_selected(self) -> None:
        share = self.selected_share()
        if not share:
            return
        if transfer.is_expired(share):
            messagebox.showinfo("Link expired", "This share has expired. Revoke it to remove the stored copy.")
            return
        try:
            link = self.link_for(share)
        except ValueError as error:
            messagebox.showerror("Public address not ready", str(error))
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(link)
        self.set_status(f"Copied public link: {link}", "SuccessStatus.TLabel")

    def revoke_selected(self) -> None:
        share = self.selected_share()
        if not share:
            return
        if not messagebox.askyesno("Revoke share", f"Revoke the link and delete the stored copy of '{share['original_name']}'?"):
            return
        try:
            transfer.delete_share(share["id"])
        except (OSError, transfer.ShareDatabaseError) as error:
            messagebox.showerror("Could not revoke share", str(error))
            return
        self.set_status("Share revoked and stored file deleted.", "SuccessStatus.TLabel")
        self.refresh()

    def refresh(self) -> None:
        try:
            transfer.cleanup_expired_shares()
            shares = sorted(transfer.load_shares(), key=lambda item: item["created_at"], reverse=True)
        except transfer.ShareDatabaseError:
            self.set_status("Share library is unavailable. Existing files were not changed.", "ErrorStatus.TLabel")
            return
        for item in self.tree.get_children():
            self.tree.delete(item)
        for share in shares:
            expires = "Expired" if transfer.is_expired(share) else transfer.format_datetime(share["expires_at"])
            self.tree.insert("", "end", iid=share["id"], values=(share["original_name"], expires, share["downloads"], transfer.format_size(share["size"])))

    def close(self) -> None:
        self.tunnel.stop()
        self.server.stop()
        self.root.destroy()


def main() -> None:
    # The GUI is the only management interface. A random password blocks the
    # optional browser dashboard while leaving token-based downloads public.
    transfer.ADMIN_PASSWORD = secrets.token_urlsafe(32)
    transfer.initialise_storage()
    try:
        server = TransferServer(0)  # Dynamically assign a port
        tunnel = QuickTunnel(server.port)
        tunnel.start()
    except (OSError, FileNotFoundError) as error:
        error_root = tk.Tk()
        apply_window_icon(error_root)
        error_root.withdraw()
        messagebox.showerror("MyTransfer could not start", str(error))
        return
    server.start()
    root = tk.Tk()
    MyTransferGUI(root, server, tunnel)
    root.mainloop()


if __name__ == "__main__":
    main()
