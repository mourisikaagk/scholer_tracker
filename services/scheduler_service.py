import time
import threading
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from .collector_service import collector_service
import config

logger = logging.getLogger("scholartrack.scheduler")

class SchedulerService:
    def __init__(self, interval_seconds: int = 3600):
        self.interval = interval_seconds
        self.last_run: Optional[datetime] = None
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.last_manual_trigger: float = 0.0

    def start_scheduler(self):
        """Starts background monitoring thread."""
        with self._lock:
            if self.is_running:
                return
            self.is_running = True
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            logger.info("Scheduler service started successfully in background.")

    def _run_loop(self):
        # Initial run shortly after startup
        time.sleep(2)
        while self.is_running:
            try:
                logger.info("Executing scheduled periodic source refresh...")
                collector_service.refresh_all()
                self.last_run = datetime.now(timezone.utc)
            except Exception as e:
                logger.error(f"Error in scheduler execution cycle: {e}")
            
            # Sleep in short increments to allow rapid shutdown
            for _ in range(self.interval):
                if not self.is_running:
                    break
                time.sleep(1)

    def trigger_manual_refresh(self, force: bool = False) -> Dict[str, Any]:
        """Triggers manual refresh with cooldown enforcement."""
        now = time.time()
        cooldown = config.MANUAL_REFRESH_COOLDOWN_SECONDS
        
        if not force and (now - self.last_manual_trigger < cooldown):
            remaining = int(cooldown - (now - self.last_manual_trigger))
            return {
                "success": False,
                "message": f"Rate limit cooldown active. Please wait {remaining} seconds before refreshing again."
            }

        self.last_manual_trigger = now
        results = collector_service.refresh_all()
        self.last_run = datetime.now(timezone.utc)
        return {
            "success": True,
            "message": "Manual refresh completed across all approved sources.",
            "results": results
        }

    def stop(self):
        self.is_running = False

scheduler_service = SchedulerService(interval_seconds=config.DEFAULT_REFRESH_INTERVAL_MINUTES * 60)
