
import json
import logging
import os
import threading
import uuid

from datetime import datetime, timezone
from pathlib import Path
from logging.handlers import RotatingFileHandler


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "diagnostic.log"

MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5

DIAGNOSTICS_ENABLED = (
    os.environ.get(
        "POWERGAME_DIAGNOSTIC",
        "0"
    ).strip().lower()
    in ("1", "true", "yes", "on")
)

LOGGER_NAME = "powergame.diagnostics"

_lock = threading.RLock()
_logger = None


# ============================================================
# JSON FORMATTER
# ============================================================

class JSONFormatter(logging.Formatter):

    def format(self, record):

        event_data = getattr(
            record,
            "event_data",
            {}
        )

        return json.dumps(
            event_data,
            ensure_ascii=False,
            default=str
        )


# ============================================================
# LOGGER INITIALIZATION
# ============================================================

def _get_logger():

    global _logger

    if not DIAGNOSTICS_ENABLED:
        return None

    with _lock:

        if _logger is not None:
            return _logger

        try:

            LOG_DIR.mkdir(
                parents=True,
                exist_ok=True
            )

            logger = logging.getLogger(
                LOGGER_NAME
            )

            logger.setLevel(logging.INFO)
            logger.propagate = False

            if not logger.handlers:

                handler = RotatingFileHandler(
                    LOG_FILE,
                    maxBytes=MAX_BYTES,
                    backupCount=BACKUP_COUNT,
                    encoding="utf-8"
                )

                handler.setFormatter(
                    JSONFormatter()
                )

                logger.addHandler(handler)

            _logger = logger

            return logger

        except Exception:
            return None


# ============================================================
# REQUEST CORRELATION
# ============================================================

def new_request_id():

    return str(uuid.uuid4())


# ============================================================
# EVENT RECORDING
# ============================================================

def emit(request_id, event, data=None):

    if not DIAGNOSTICS_ENABLED:
        return False

    logger = _get_logger()

    if logger is None:
        return False

    envelope = {
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(timespec="milliseconds"),
        "request_id": str(
            request_id or "unknown"
        ),
        "event": str(event),
        "data": (
            data if isinstance(data, dict)
            else {}
        )
    }

    try:

        logger.info(
            str(event),
            extra={
                "event_data": envelope
            }
        )

        return True

    except Exception:
        return False


# ============================================================
# LOG FILE DISCOVERY
# ============================================================

def _log_files():

    files = []

    for index in range(
        BACKUP_COUNT,
        0,
        -1
    ):

        path = Path(
            f"{LOG_FILE}.{index}"
        )

        if path.exists():
            files.append(path)

    if LOG_FILE.exists():
        files.append(LOG_FILE)

    return files


# ============================================================
# LOG READING
# ============================================================

def _read_events():

    events = []

    if not DIAGNOSTICS_ENABLED:
        return events

    try:

        with _lock:

            logger = logging.getLogger(
                LOGGER_NAME
            )

            handlers = list(
                logger.handlers
            )

            # Prevent simultaneous writes or rotation
            # while the log files are being read.

            for handler in handlers:
                handler.acquire()

            try:

                for path in _log_files():

                    try:

                        with path.open(
                            "r",
                            encoding="utf-8"
                        ) as log_file:

                            for line in log_file:

                                try:

                                    event = json.loads(
                                        line
                                    )

                                    if isinstance(
                                        event,
                                        dict
                                    ):
                                        events.append(
                                            event
                                        )

                                except (
                                    json.JSONDecodeError,
                                    TypeError
                                ):
                                    continue

                    except OSError:
                        continue

            finally:

                for handler in reversed(
                    handlers
                ):
                    handler.release()

        return events

    except Exception:
        return []


# ============================================================
# DIAGNOSTIC RETRIEVAL
# ============================================================

def get_recent_events(limit=100):

    try:

        limit = max(
            1,
            min(int(limit), 1000)
        )

        events = _read_events()

        return events[-limit:]

    except Exception:
        return []


def get_request_events(request_id):

    if not request_id:
        return []

    try:

        request_id = str(request_id)

        return [
            event
            for event in _read_events()
            if event.get("request_id") == request_id
        ]

    except Exception:
        return []


# ============================================================
# CLEAR DIAGNOSTICS
# ============================================================

def clear_diagnostics():

    global _logger

    if not DIAGNOSTICS_ENABLED:
        return False

    try:

        with _lock:

            logger = logging.getLogger(
                LOGGER_NAME
            )

            # Close and detach handlers before deleting
            # files. This is necessary on Windows.

            for handler in list(
                logger.handlers
            ):

                handler.acquire()

                try:

                    try:
                        handler.flush()
                    except Exception:
                        pass

                    logger.removeHandler(
                        handler
                    )

                    handler.close()

                finally:
                    handler.release()

            # Force logger initialization on the next
            # diagnostic event.

            _logger = None

            # Remove the active log and all backups.

            success = True

            for path in _log_files():

                try:

                    path.unlink(
                        missing_ok=True
                    )

                except OSError:
                    success = False

            return success

    except Exception:
        return False


# ============================================================
# DIAGNOSTIC STATUS
# ============================================================

def get_status():

    return {
        "enabled": DIAGNOSTICS_ENABLED,
        "max_file_size_bytes": MAX_BYTES,
        "backup_count": BACKUP_COUNT,
        "log_file": str(LOG_FILE),
        "log_directory": str(LOG_DIR)
    }
