"""Logging for acme_widget scripts.

Writes to $SPLUNK_HOME/var/log/splunk/acme_widget.log, which Splunk indexes into
_internal (search: index=_internal source=*acme_widget.log). Falls back to stderr
when run by hand outside Splunk. Never pass secrets, session keys or raw payloads
to the logger.
"""
import logging
import logging.handlers
import os
import sys

APP_ID = "acme_widget"


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(f"{APP_ID}.{name}")
    if logger.handlers:
        return logger
    logger.setLevel(level)
    logger.propagate = False
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s pid=%(process)d component=%(name)s %(message)s")
    splunk_home = os.environ.get("SPLUNK_HOME")
    handler: logging.Handler
    if splunk_home:
        path = os.path.join(splunk_home, "var", "log", "splunk", f"{APP_ID}.log")
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5)
    else:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger
