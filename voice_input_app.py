import queue
import tkinter as tk
from tkinter import messagebox, ttk

from app_config import load_config, save_config
from voice_input_core import DictationEngine, GlobalHotkeyController


BG = "#f3f5f8"
CARD = "#ffffff"
TEXT = "#17202a"
MUTED = "#667085"
ACCENT = "#2563eb"
BORDER = "#d7dce3"
GOOD = "#16a34a"
WARN = "#f59e0b"
BAD = "#dc2626"


class VoiceInputApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Volc Voice Input")
        self.root.geometry("760x560")
        self.root.minsize(700, 520)
        self.root.configure(bg=BG)

        self.ui_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.config = load_config()
        self.engine: DictationEngine | None = None
        self.hotkeys: GlobalHotkeyController | None = None
        self.hotkeys_enabled = False

        self.status_var = tk.StringVar(value="Idle")
        self.hotkey_var = tk.StringVar(value="Hotkeys off")
        self.partial_var = tk.StringVar(value="Hold F8 to start dictation.")
        self.final_var = tk.StringVar(value="Your latest finished transcript will appear here.")
        self.api_key_var = tk.StringVar(value=self.config["api_key"])
        self.ark_api_key_var = tk.StringVar(value=self.config["ark_api_key"])
        self.ark_base_url_var = tk.StringVar(value=self.config["ark_base_url"])
        self.ark_model_var = tk.StringVar(value=self.config["ark_model"])
        self.polish_prompt_var = tk.StringVar(value=self.config["polish_prompt"])
        self.injector_var = tk.StringVar(value=self.config["injector"])
        self.stream_output_var = tk.BooleanVar(value=bool(self.config["stream_output"]))
        self.dictation_hotkey_var = tk.StringVar(value=self.config["dictation_hotkey"])
        self.polish_hotkey_var = tk.StringVar(value=self.config["polish_hotkey"])
        self.exit_hotkey_var = tk.StringVar(value=self.config["exit_hotkey"])
        self.status_dot_color = BAD
        self.overlay = None

        self._configure_styles()
        self._build_ui()
        self._build_overlay()
        self._apply_engine()
        self.root.after(50, self._drain_ui_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("App.TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, relief="flat")
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 19, "bold"))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 10))
        style.configure("Section.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 11, "bold"))
        style.configure("Field.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
        style.configure(
            "Primary.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(14, 8),
            foreground="white",
            background=ACCENT,
            borderwidth=0,
        )
        style.map("Primary.TButton", background=[("active", "#1d4ed8")])
        style.configure(
            "Secondary.TButton",
            font=("Segoe UI", 10),
            padding=(12, 8),
            foreground=TEXT,
            background=CARD,
            bordercolor=BORDER,
            lightcolor=CARD,
            darkcolor=CARD,
        )
        style.map("Secondary.TButton", background=[("active", "#eef2ff")])
        style.configure("Tool.TCheckbutton", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Tool.TCombobox", fieldbackground=CARD, background=CARD)

    def _build_ui(self) -> None:
        shell = ttk.Frame(self.root, style="App.TFrame", padding=18)
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(2, weight=1)

        header = ttk.Frame(shell, style="App.TFrame")
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        ttk.Label(header, text="Volc Voice Input", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            header,
            text="F8 direct dictation, F7 polish with Doubao, F9 stop hotkey mode.",
            style="Muted.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))

        hero = tk.Frame(shell, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        hero.grid(row=1, column=0, sticky="ew", pady=(14, 12))
        hero.grid_columnconfigure(1, weight=1)
        hero.grid_columnconfigure(2, weight=1)

        self.status_canvas = tk.Canvas(hero, width=18, height=18, bg=CARD, highlightthickness=0)
        self.status_canvas.grid(row=0, column=0, rowspan=2, padx=(16, 10), pady=16)
        self.status_dot = self.status_canvas.create_oval(2, 2, 16, 16, fill=self.status_dot_color, outline="")

        self.status_label = tk.Label(hero, textvariable=self.status_var, bg=CARD, fg=TEXT, font=("Segoe UI", 16, "bold"))
        self.status_label.grid(row=0, column=1, sticky="w", pady=(14, 0))
        self.hotkey_label = tk.Label(hero, textvariable=self.hotkey_var, bg=CARD, fg=MUTED, font=("Segoe UI", 10))
        self.hotkey_label.grid(row=1, column=1, sticky="w", pady=(3, 14))

        action_bar = tk.Frame(hero, bg=CARD)
        action_bar.grid(row=0, column=2, rowspan=2, sticky="e", padx=16)
        self.hotkey_button = ttk.Button(action_bar, text="Enable Hotkeys", style="Primary.TButton", command=self._toggle_hotkeys)
        self.hotkey_button.grid(row=0, column=0, padx=(0, 8))
        ttk.Button(action_bar, text="Save Settings", style="Secondary.TButton", command=self._save_config).grid(row=0, column=1)

        content = ttk.Frame(shell, style="App.TFrame")
        content.grid(row=2, column=0, sticky="nsew")
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=2)
        content.rowconfigure(1, weight=1)

        transcript_card = tk.Frame(content, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        transcript_card.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, 10))
        transcript_card.grid_columnconfigure(0, weight=1)
        transcript_card.grid_rowconfigure(3, weight=1)

        tk.Label(transcript_card, text="Live Transcript", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14, 6)
        )
        tk.Label(
            transcript_card,
            text="Partial recognition updates appear here while you are still speaking.",
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 9),
        ).grid(row=1, column=0, sticky="w", padx=16)
        self.partial_label = tk.Label(
            transcript_card,
            textvariable=self.partial_var,
            bg="#fbfcfe",
            fg=TEXT,
            justify="left",
            wraplength=410,
            anchor="nw",
            padx=14,
            pady=14,
            font=("Segoe UI", 12),
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        self.partial_label.grid(row=2, column=0, sticky="nsew", padx=16, pady=(10, 16))

        tk.Label(transcript_card, text="Last Final Result", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).grid(
            row=3, column=0, sticky="sw", padx=16, pady=(0, 6)
        )
        self.final_label = tk.Label(
            transcript_card,
            textvariable=self.final_var,
            bg="#fbfcfe",
            fg=TEXT,
            justify="left",
            wraplength=410,
            anchor="nw",
            padx=14,
            pady=14,
            font=("Segoe UI", 11),
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        self.final_label.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 16))

        settings_card = tk.Frame(content, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        settings_card.grid(row=0, column=1, sticky="nsew", pady=(0, 10))
        settings_card.grid_columnconfigure(0, weight=1)

        tk.Label(settings_card, text="Settings", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14, 10)
        )
        ttk.Label(settings_card, text="API Key", style="Field.TLabel").grid(row=1, column=0, sticky="w", padx=16)
        ttk.Entry(settings_card, textvariable=self.api_key_var, show="*").grid(row=2, column=0, sticky="ew", padx=16, pady=(4, 10))

        row = ttk.Frame(settings_card, style="Card.TFrame")
        row.grid(row=3, column=0, sticky="ew", padx=16)
        row.columnconfigure(1, weight=1)
        ttk.Label(row, text="Injector", style="Field.TLabel").grid(row=0, column=0, sticky="w")
        injector_box = ttk.Combobox(
            row,
            textvariable=self.injector_var,
            values=("pynput", "auto", "win32"),
            state="readonly",
            width=12,
            style="Tool.TCombobox",
        )
        injector_box.grid(row=0, column=1, sticky="e")
        injector_box.bind("<<ComboboxSelected>>", lambda _e: self._apply_engine())

        ttk.Label(settings_card, text="Ark API Key (for F7 polish)", style="Field.TLabel").grid(row=4, column=0, sticky="w", padx=16, pady=(12, 0))
        ttk.Entry(settings_card, textvariable=self.ark_api_key_var, show="*").grid(row=5, column=0, sticky="ew", padx=16, pady=(4, 10))
        ttk.Label(settings_card, text="Ark Model", style="Field.TLabel").grid(row=6, column=0, sticky="w", padx=16)
        ttk.Entry(settings_card, textvariable=self.ark_model_var).grid(row=7, column=0, sticky="ew", padx=16, pady=(4, 10))

        hotkeys_row = ttk.Frame(settings_card, style="Card.TFrame")
        hotkeys_row.grid(row=8, column=0, sticky="ew", padx=16)
        for idx in range(6):
            hotkeys_row.columnconfigure(idx, weight=1 if idx % 2 else 0)
        ttk.Label(hotkeys_row, text="F8 Mode", style="Field.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Combobox(hotkeys_row, textvariable=self.dictation_hotkey_var, values=self._hotkey_values(), width=8, state="readonly").grid(row=0, column=1, sticky="ew", padx=(6, 10))
        ttk.Label(hotkeys_row, text="F7 Mode", style="Field.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Combobox(hotkeys_row, textvariable=self.polish_hotkey_var, values=self._hotkey_values(), width=8, state="readonly").grid(row=0, column=3, sticky="ew", padx=(6, 10))
        ttk.Label(hotkeys_row, text="Exit", style="Field.TLabel").grid(row=0, column=4, sticky="w")
        ttk.Combobox(hotkeys_row, textvariable=self.exit_hotkey_var, values=self._hotkey_values(), width=8, state="readonly").grid(row=0, column=5, sticky="ew", padx=(6, 0))

        ttk.Checkbutton(
            settings_card,
            text="Stream output while speaking",
            variable=self.stream_output_var,
            command=self._apply_engine,
            style="Tool.TCheckbutton",
        ).grid(row=9, column=0, sticky="w", padx=16, pady=(12, 12))

        ttk.Label(settings_card, text="F7 Polish Prompt", style="Field.TLabel").grid(row=10, column=0, sticky="w", padx=16)
        prompt_box = tk.Text(settings_card, height=4, wrap="word", bd=0, bg="#fbfcfe", fg=TEXT, font=("Segoe UI", 9), highlightbackground=BORDER, highlightthickness=1)
        prompt_box.grid(row=11, column=0, sticky="ew", padx=16, pady=(4, 10))
        prompt_box.insert("1.0", self.polish_prompt_var.get())
        self.prompt_box = prompt_box

        notes = tk.Label(
            settings_card,
            text="Recommended\n\n- Keep injector on pynput\n- F8 for direct dictation\n- F7 for Doubao polish\n- Use the floating pill instead of leaving this window on screen",
            bg="#fbfcfe",
            fg=MUTED,
            justify="left",
            anchor="nw",
            padx=12,
            pady=12,
            font=("Segoe UI", 9),
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        notes.grid(row=12, column=0, sticky="ew", padx=16, pady=(0, 16))

        activity_card = tk.Frame(content, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        activity_card.grid(row=1, column=1, sticky="nsew")
        activity_card.grid_columnconfigure(0, weight=1)
        activity_card.grid_rowconfigure(1, weight=1)

        top_bar = tk.Frame(activity_card, bg=CARD)
        top_bar.grid(row=0, column=0, sticky="ew")
        tk.Label(top_bar, text="Activity", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(side="left", padx=16, pady=(14, 8))
        tk.Label(top_bar, text="Low-drama logs for debugging", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(
            side="right", padx=16, pady=(14, 8)
        )

        self.log_text = tk.Text(
            activity_card,
            height=12,
            wrap="word",
            bd=0,
            bg="#fbfcfe",
            fg=TEXT,
            insertbackground=TEXT,
            font=("Consolas", 9),
            padx=12,
            pady=12,
        )
        self.log_text.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16))
        self.log_text.configure(state="disabled")

    def _save_config(self) -> None:
        self._sync_config_from_ui()
        save_config(self.config)
        self._apply_engine()
        self._queue_log("Configuration saved")

    def _sync_config_from_ui(self) -> None:
        self.config["api_key"] = self.api_key_var.get().strip()
        self.config["ark_api_key"] = self.ark_api_key_var.get().strip()
        self.config["ark_base_url"] = self.ark_base_url_var.get().strip() or self.config["ark_base_url"]
        self.config["ark_model"] = self.ark_model_var.get().strip()
        self.config["polish_prompt"] = self.prompt_box.get("1.0", "end").strip()
        self.config["injector"] = self.injector_var.get().strip() or "pynput"
        self.config["stream_output"] = bool(self.stream_output_var.get())
        self.config["dictation_hotkey"] = self.dictation_hotkey_var.get().strip().lower()
        self.config["polish_hotkey"] = self.polish_hotkey_var.get().strip().lower()
        self.config["exit_hotkey"] = self.exit_hotkey_var.get().strip().lower()

    def _apply_engine(self, allow_hotkey_restart: bool = True) -> None:
        api_key = self.api_key_var.get().strip()
        self._sync_config_from_ui()
        if not api_key:
            self.engine = None
            self._set_status("Missing API key")
            return
        self.engine = DictationEngine(
            api_key=api_key,
            injector=self.config["injector"],
            stream_output=self.config["stream_output"],
            ark_api_key=self.config["ark_api_key"],
            ark_base_url=self.config["ark_base_url"],
            ark_model=self.config["ark_model"],
            polish_prompt=self.config["polish_prompt"],
            on_log=self._queue_log,
            on_status=lambda text: self.ui_queue.put(("status", text)),
            on_partial=lambda text: self.ui_queue.put(("partial", text)),
            on_final=lambda text: self.ui_queue.put(("final", text)),
        )
        if self.hotkeys_enabled and allow_hotkey_restart:
            self._restart_hotkeys()
        else:
            self._set_status("Idle")

    def _toggle_hotkeys(self) -> None:
        if self.hotkeys_enabled:
            self._disable_hotkeys()
        else:
            self._enable_hotkeys()

    def _enable_hotkeys(self) -> None:
        self._apply_engine(allow_hotkey_restart=False)
        if self.engine is None:
            messagebox.showwarning("Missing API key", "Please enter and save your API key first.")
            return
        self.hotkeys = GlobalHotkeyController(
            self.engine,
            dictation_hotkey=self.config["dictation_hotkey"],
            polish_hotkey=self.config["polish_hotkey"],
            exit_hotkey=self.config["exit_hotkey"],
            on_exit=lambda: self.root.after(0, self._disable_hotkeys),
        )
        self.hotkeys.start()
        self.hotkeys_enabled = True
        self.hotkey_button.configure(text="Disable Hotkeys", style="Secondary.TButton")
        self.hotkey_var.set(
            f"Hotkeys on  |  {self.config['dictation_hotkey'].upper()} direct  |  {self.config['polish_hotkey'].upper()} polish  |  {self.config['exit_hotkey'].upper()} stop"
        )
        self._set_status("Ready")
        self._queue_log("Hotkeys enabled")

    def _disable_hotkeys(self) -> None:
        if self.hotkeys is not None:
            self.hotkeys.stop()
            self.hotkeys = None
        self.hotkeys_enabled = False
        self.hotkey_button.configure(text="Enable Hotkeys", style="Primary.TButton")
        self.hotkey_var.set("Hotkeys off")
        if self.status_var.get() != "Missing API key":
            self._set_status("Idle")
        self._queue_log("Hotkeys disabled")

    def _restart_hotkeys(self) -> None:
        if not self.hotkeys_enabled:
            return
        self._apply_engine(allow_hotkey_restart=False)
        if self.hotkeys is not None:
            self.hotkeys.stop()
        self.hotkeys = GlobalHotkeyController(
            self.engine,
            dictation_hotkey=self.config["dictation_hotkey"],
            polish_hotkey=self.config["polish_hotkey"],
            exit_hotkey=self.config["exit_hotkey"],
            on_exit=lambda: self.root.after(0, self._disable_hotkeys),
        )
        self.hotkeys.start()
        self._queue_log("Hotkeys reloaded with updated settings")

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)
        lowered = text.lower()
        if "listening" in lowered:
            color = GOOD
        elif "finishing" in lowered or "ready" in lowered:
            color = WARN if "finishing" in lowered else ACCENT
        elif "error" in lowered or "missing" in lowered:
            color = BAD
        else:
            color = MUTED
        self.status_dot_color = color
        self.status_canvas.itemconfig(self.status_dot, fill=color)
        self._update_overlay(text, color)

    def _queue_log(self, message: str) -> None:
        self.ui_queue.put(("log", f"{time_stamp()}  {message}"))

    def _drain_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "status":
                    self._set_status(payload)
                elif kind == "partial":
                    self.partial_var.set(payload)
                elif kind == "final":
                    self.final_var.set(payload)
                    self.partial_var.set(payload)
                elif kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", payload + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(50, self._drain_ui_queue)

    def _on_close(self) -> None:
        self._sync_config_from_ui()
        save_config(self.config)
        self._disable_hotkeys()
        if self.overlay is not None:
            self.overlay.destroy()
        self.root.destroy()

    def _build_overlay(self) -> None:
        overlay = tk.Toplevel(self.root)
        overlay.withdraw()
        overlay.overrideredirect(True)
        overlay.attributes("-topmost", True)
        overlay.configure(bg="#111827")
        frame = tk.Frame(overlay, bg="#111827", padx=12, pady=8)
        frame.pack(fill="both", expand=True)
        canvas = tk.Canvas(frame, width=10, height=10, bg="#111827", highlightthickness=0)
        canvas.pack(side="left", padx=(0, 8))
        dot = canvas.create_oval(1, 1, 9, 9, fill=BAD, outline="")
        label = tk.Label(frame, text="Idle", bg="#111827", fg="white", font=("Segoe UI", 10, "bold"))
        label.pack(side="left")
        self.overlay = overlay
        self.overlay_dot = dot
        self.overlay_canvas = canvas
        self.overlay_label = label

    def _update_overlay(self, text: str, color: str) -> None:
        if self.overlay is None:
            return
        active = any(word in text.lower() for word in ("listening", "finishing", "polishing", "ready", "error"))
        if not self.hotkeys_enabled and text.lower() in ("idle", "missing api key"):
            self.overlay.withdraw()
            return
        self.overlay_label.configure(text=text)
        self.overlay_canvas.itemconfig(self.overlay_dot, fill=color)
        self.overlay.update_idletasks()
        width = self.overlay.winfo_reqwidth()
        height = self.overlay.winfo_reqheight()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(16, (screen_w - width) // 2)
        y = max(16, screen_h - height - 96)
        self.overlay.geometry(f"+{x}+{y}")
        self.overlay.deiconify()
        if text.lower() == "idle" and not active:
            self.overlay.withdraw()

    @staticmethod
    def _hotkey_values():
        return [f"f{i}" for i in range(1, 13)]


def time_stamp() -> str:
    import time

    return time.strftime("%H:%M:%S")


def main() -> None:
    root = tk.Tk()
    VoiceInputApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
