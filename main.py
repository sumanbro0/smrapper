"""tkinter GUI for the Google Maps Playwright scraper."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from scraper.csv_export import write_exports
from scraper.maps_scraper import scrape_maps


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Maps Business Scraper")
        self.geometry("520x300")
        self.minsize(480, 280)

        self._stop_flag = threading.Event()
        self._worker: threading.Thread | None = None
        self._messages: queue.Queue[tuple[str, object]] = queue.Queue()

        self.query_var = tk.StringVar()
        self.max_var = tk.StringVar(value="50")
        self.output_var = tk.StringVar(
            value=str(Path.cwd() / "maps-businesses.csv")
        )
        self.headless_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Enter a search and click Start.")

        self._build()
        self.after(100, self._poll_queue)

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 6}
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="Search query").grid(row=0, column=0, sticky=tk.W, **pad)
        ttk.Entry(frame, textvariable=self.query_var, width=48).grid(
            row=0, column=1, columnspan=2, sticky=tk.EW, **pad
        )

        ttk.Label(frame, text="Max results").grid(row=1, column=0, sticky=tk.W, **pad)
        ttk.Entry(frame, textvariable=self.max_var, width=10).grid(
            row=1, column=1, sticky=tk.W, **pad
        )

        ttk.Label(frame, text="Output CSV").grid(row=2, column=0, sticky=tk.W, **pad)
        ttk.Entry(frame, textvariable=self.output_var).grid(
            row=2, column=1, sticky=tk.EW, **pad
        )
        ttk.Button(frame, text="Browse…", command=self._browse).grid(
            row=2, column=2, sticky=tk.E, **pad
        )

        ttk.Checkbutton(
            frame,
            text="Headless mode (hide browser window)",
            variable=self.headless_var,
        ).grid(row=3, column=0, columnspan=3, sticky=tk.W, **pad)

        btns = ttk.Frame(frame)
        btns.grid(row=4, column=0, columnspan=3, sticky=tk.EW, **pad)
        self.start_btn = ttk.Button(btns, text="Start", command=self._start)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.stop_btn = ttk.Button(
            btns, text="Stop", command=self._stop, state=tk.DISABLED
        )
        self.stop_btn.pack(side=tk.LEFT)

        ttk.Label(frame, textvariable=self.status_var, wraplength=480).grid(
            row=5, column=0, columnspan=3, sticky=tk.W, **pad
        )

        frame.columnconfigure(1, weight=1)

    def _browse(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Save CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile="maps-businesses.csv",
        )
        if path:
            self.output_var.set(path)

    def _set_running(self, running: bool) -> None:
        self.start_btn.configure(state=tk.DISABLED if running else tk.NORMAL)
        self.stop_btn.configure(state=tk.NORMAL if running else tk.DISABLED)

    def _start(self) -> None:
        query = self.query_var.get().strip()
        if not query:
            messagebox.showwarning("Missing query", "Enter a Google Maps search query.")
            return
        try:
            max_results = int(self.max_var.get().strip())
        except ValueError:
            messagebox.showwarning("Invalid max", "Max results must be a number.")
            return
        if max_results < 1:
            messagebox.showwarning("Invalid max", "Max results must be at least 1.")
            return

        output = self.output_var.get().strip() or str(Path.cwd() / "maps-businesses.csv")
        self.output_var.set(output)
        headless = bool(self.headless_var.get())

        self._stop_flag.clear()
        self._set_running(True)
        self.status_var.set("Starting…")

        self._worker = threading.Thread(
            target=self._run_scrape,
            args=(query, max_results, output, headless),
            daemon=True,
        )
        self._worker.start()

    def _stop(self) -> None:
        self._stop_flag.set()
        self.status_var.set("Stopping…")

    def _run_scrape(
        self, query: str, max_results: int, output: str, headless: bool
    ) -> None:
        def on_progress(msg: str) -> None:
            self._messages.put(("status", msg))

        try:
            result = scrape_maps(
                query,
                max_results,
                headless=headless,
                should_stop=self._stop_flag.is_set,
                on_progress=on_progress,
            )
            if result.rows:
                csv_path, json_path = write_exports(output, result.rows)
                self._messages.put(
                    (
                        "done",
                        {
                            "count": len(result.rows),
                            "csv_path": str(csv_path),
                            "json_path": str(json_path),
                            "stopped": result.stopped,
                            "error": result.error,
                        },
                    )
                )
            else:
                self._messages.put(
                    (
                        "done",
                        {
                            "count": 0,
                            "csv_path": output,
                            "stopped": result.stopped,
                            "error": result.error or "No businesses collected.",
                        },
                    )
                )
        except Exception as exc:  # noqa: BLE001
            self._messages.put(
                ("done", {"count": 0, "csv_path": output, "error": str(exc)})
            )

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._messages.get_nowait()
                if kind == "status":
                    self.status_var.set(str(payload))
                elif kind == "done":
                    self._set_running(False)
                    data = payload if isinstance(payload, dict) else {}
                    count = int(data.get("count") or 0)
                    csv_path = data.get("csv_path") or ""
                    json_path = data.get("json_path") or ""
                    error = data.get("error")
                    stopped = bool(data.get("stopped"))
                    if count:
                        note = "Stopped early. " if stopped else ""
                        self.status_var.set(
                            f"{note}Saved {count} businesses to\n{csv_path}\n{json_path}"
                        )
                        if error:
                            messagebox.showwarning("Finished with issues", error)
                    else:
                        self.status_var.set(error or "Nothing to save.")
                        messagebox.showerror(
                            "Scrape failed", error or "No businesses found."
                        )
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
