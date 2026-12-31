"""Single-owner local morning timer. Offline matching only, no paid web search."""
from datetime import datetime
from threading import Event, Thread


class Morning:
    def __init__(self, scanner):
        self.scanner = scanner
        self.stop = Event()
        self.thread = Thread(target=self.loop, name="discovery-morning", daemon=True)

    def tick(self, local):
        store = self.scanner.store
        opts = self.scanner.options()
        today = local.date().isoformat()
        if not opts.morning or local.hour < opts.hour or store.setting("morning_day") == today:
            return
        if store.setting("scan_pending") or self.scanner.lock.locked():
            return
        self.scanner.scan(opts,scheduled=True)
        store.save_setting("morning_day",today)

    def loop(self):
        while not self.stop.wait(60):
            try:
                self.tick(datetime.now().astimezone())
            except Exception:
                self.scanner.progress = {"step":"morning","status":"error"}

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)
