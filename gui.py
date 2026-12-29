import os
from pathlib import Path
import signal
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk


PROJECT_DIR = Path(__file__).resolve().parent
SAVES_DIR = PROJECT_DIR / "saves"
SCRIPTS = {
    "initialize": ("initialize_browser.py", "Initialize browser"),
    "scrape": ("menu_scraper.py", "Open dining menu"),
}
POLL_INTERVAL_MS = 500


class DiningScraperApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.process: subprocess.Popen[bytes] | None = None
        self.exit_when_finished = False
        self.stop_requested = False

        root.title("Westtown Dining Scraper")
        root.geometry("520x370")
        root.minsize(480, 340)
        root.protocol("WM_DELETE_WINDOW", self.request_exit)

        container = ttk.Frame(root, padding=20)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Westtown Dining Scraper",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor=tk.W)
        ttk.Label(
            container,
            text=(
                "Choose a task. Browser automation runs in a separate "
                "console so you can complete sign-in and MFA manually."
            ),
            wraplength=460,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(6, 16))

        actions = ttk.LabelFrame(container, text="Tasks", padding=12)
        actions.pack(fill=tk.X)

        self.initialize_button = ttk.Button(
            actions,
            text="Initialize browser (first-time sign-in)",
            command=lambda: self.start_script("initialize"),
        )
        self.initialize_button.pack(fill=tk.X, pady=4)

        self.scrape_button = ttk.Button(
            actions,
            text="Open dining menu",
            command=lambda: self.start_script("scrape"),
        )
        self.scrape_button.pack(fill=tk.X, pady=4)

        self.stop_button = ttk.Button(
            actions,
            text="Stop running task",
            command=self.stop_script,
            state=tk.DISABLED,
        )
        self.stop_button.pack(fill=tk.X, pady=4)

        history = ttk.LabelFrame(container, text="Saved menu history", padding=12)
        history.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(
            history,
            text="Open menu history folder",
            command=self.open_saves_folder,
        ).pack(fill=tk.X)

        self.status = tk.StringVar(value="Ready")
        ttk.Label(
            container,
            textvariable=self.status,
            wraplength=460,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(14, 8))

        footer = ttk.Frame(container)
        footer.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Button(footer, text="Exit", command=self.request_exit).pack(
            side=tk.RIGHT
        )

    def open_saves_folder(self) -> None:
        SAVES_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(SAVES_DIR))
        except OSError as error:
            messagebox.showerror(
                "Could not open menu history",
                str(error),
                parent=self.root,
            )
            return
        self.status.set(f"Opened menu history: {SAVES_DIR}")

    def start_script(self, script_key: str) -> None:
        if self.process is not None:
            messagebox.showwarning(
                "Task already running",
                "Wait for the current task to finish before starting another.",
                parent=self.root,
            )
            return

        script_name, display_name = SCRIPTS[script_key]
        script_path = PROJECT_DIR / script_name
        if not script_path.is_file():
            messagebox.showerror(
                "Script not found",
                f"Could not find {script_name} in the project folder.",
                parent=self.root,
            )
            return

        creation_flags = 0
        if os.name == "nt":
            creation_flags = (
                subprocess.CREATE_NEW_CONSOLE
                | subprocess.CREATE_NEW_PROCESS_GROUP
            )

        try:
            self.process = subprocess.Popen(
                [sys.executable, str(script_path)],
                cwd=PROJECT_DIR,
                creationflags=creation_flags,
            )
        except OSError as error:
            self.process = None
            messagebox.showerror(
                "Could not start task",
                str(error),
                parent=self.root,
            )
            return

        self.stop_requested = False
        self.initialize_button.configure(state=tk.DISABLED)
        self.scrape_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self.status.set(
            f"{display_name} is running. Use its console window for prompts."
        )
        self.root.after(POLL_INTERVAL_MS, self.check_process)

    def check_process(self) -> None:
        if self.process is None:
            return

        return_code = self.process.poll()
        if return_code is None:
            self.root.after(POLL_INTERVAL_MS, self.check_process)
            return

        self.process = None
        self.initialize_button.configure(state=tk.NORMAL)
        self.scrape_button.configure(state=tk.NORMAL)
        self.stop_button.configure(state=tk.DISABLED)

        if self.stop_requested:
            self.status.set("Task stopped.")
        elif return_code == 0:
            self.status.set("Task finished successfully.")
        elif return_code < 0:
            self.status.set("Task was stopped.")
        else:
            self.status.set(
                f"Task exited with error code {return_code}. "
                "See its console window for details."
            )

        if self.exit_when_finished:
            self.root.destroy()

    def stop_script(self) -> None:
        if self.process is None:
            return

        self.stop_requested = True
        self.stop_button.configure(state=tk.DISABLED)
        self.status.set("Stopping task and waiting for browser cleanup...")
        try:
            if os.name == "nt":
                self.process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                self.process.terminate()
        except OSError as error:
            self.stop_requested = False
            self.exit_when_finished = False
            self.status.set(f"Could not stop task: {error}")
            self.stop_button.configure(state=tk.NORMAL)

    def request_exit(self) -> None:
        if self.process is None:
            self.root.destroy()
            return

        should_stop = messagebox.askyesno(
            "Task is running",
            "Stop the current task and exit after the browser closes?",
            parent=self.root,
        )
        if should_stop:
            if self.stop_requested:
                self.exit_when_finished = True
                return
            self.exit_when_finished = True
            self.stop_script()


def main() -> None:
    root = tk.Tk()
    DiningScraperApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
