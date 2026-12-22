"""REST endpoint acme_widget_rest_status (persistent handler).

Reachable on the management port as /services/acme_widget/status and, through
web.conf [expose:...], from Splunk Web. Access is limited by the capability
named in restmap.conf; without one, every authenticated user could call it.
"""
import os
import sys

# Splunk does not put bin/lib on sys.path. Do it before importing anything vendored.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import json

from splunk.persistconn.application import PersistentServerConnectionApplication  # ships with Splunk

from acme_widget_logging import get_logger  # noqa: E402

logger = get_logger("acme_widget_rest_status")


class Handler(PersistentServerConnectionApplication):
    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        try:
            request = json.loads(in_string)
        except ValueError:
            return self.reply(400, {"error": "malformed request"})
        method = str(request.get("method", "")).upper()
        user = (request.get("session") or {}).get("user", "")
        # Log who did what; never log the session token, headers, cookies or the body.
        logger.info("request method=%s user=%s", method, user)
        if method == "GET":
            return self.reply(200, {"app": "acme_widget", "status": "ok"})
        return self.reply(405, {"error": "method not allowed"})

    @staticmethod
    def reply(status, body):
        return {"status": status, "payload": json.dumps(body),
                "headers": {"Content-Type": "application/json"}}
