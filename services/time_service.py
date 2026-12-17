
from datetime import datetime, timezone

from config import LOCAL_TIMEZONE


# ============================================================
# DATE AND TIME INFORMATION
# ============================================================

def get_time_info():

    now_local = datetime.now(LOCAL_TIMEZONE)
    now_utc = now_local.astimezone(timezone.utc)

    return {
        "local_time": now_local.strftime(
            "%A, %d %B %Y, %H:%M:%S %Z"
        ),
        "local_iso": now_local.isoformat(
            timespec="seconds"
        ),
        "utc_time": now_utc.isoformat(
            timespec="seconds"
        ),
        "timezone": str(LOCAL_TIMEZONE)
    }


# ============================================================
# CURRENT LOCAL TIME
# ============================================================

def current_time():

    return get_time_info()["local_time"]


# ============================================================
# CURRENT UTC TIME
# ============================================================

def utc_time():

    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )
