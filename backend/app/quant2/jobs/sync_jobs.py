"""Reserved daily jobs. QUANT2_SCHEDULER_ENABLED=false by default; nothing
runs on import or app startup. Wiring a real scheduler is a later stage."""
from app.config import settings
DAILY_JOBS = ["sync_funds", "sync_nav", "sync_market", "quality_check", "source_health"]
def scheduler_enabled() -> bool:
    return bool(settings.quant2_enabled and settings.quant2_scheduler_enabled)
