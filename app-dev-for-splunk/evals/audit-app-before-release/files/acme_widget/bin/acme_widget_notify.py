"""Custom alert action acme_widget_notify.

Splunk runs this script with --execute and writes a JSON payload to stdin.
"""
import os
import sys

# Splunk does not put bin/lib on sys.path. Do it before importing anything vendored.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import json

from acme_widget_logging import get_logger  # noqa: E402

logger = get_logger("acme_widget_notify")


def run(payload):
    configuration = payload.get("configuration") or {}
    target = (configuration.get("target") or "").strip()
    if not target:
        logger.error("missing required parameter target search=%s", payload.get("search_name"))
        return 2
    # TODO: perform the action. Verify TLS, set a timeout, treat `result` as untrusted input.
    logger.info("alert action fired search=%s sid=%s", payload.get("search_name"), payload.get("sid"))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] != "--execute":
        print("FATAL unsupported execution mode (expected --execute)", file=sys.stderr)
        sys.exit(1)
    try:
        sys.exit(run(json.loads(sys.stdin.read())))
    except Exception:
        logger.exception("alert action failed")
        sys.exit(3)
