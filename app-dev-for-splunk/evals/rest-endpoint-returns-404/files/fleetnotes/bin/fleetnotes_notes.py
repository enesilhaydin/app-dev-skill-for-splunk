"""REST handler for /fleetnotes/notes: list and add operator notes kept in a KV Store collection."""
import json
import time

import splunk.rest as rest
from splunk.persistconn.application import PersistentServerConnectionApplication

COLLECTION_URI = "/servicesNS/nobody/fleetnotes/storage/collections/data/fleetnotes_notes"
MAX_NOTE_LENGTH = 2000


class NotesHandler(PersistentServerConnectionApplication):
    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        request = json.loads(in_string)
        session = request.get("session") or {}
        token = session.get("authtoken")
        user = session.get("user", "unknown")
        method = request.get("method", "GET").upper()
        if method == "GET":
            _, content = rest.simpleRequest(
                COLLECTION_URI, sessionKey=token, method="GET", getargs={"output_mode": "json"}, raiseAllErrors=True
            )
            return {"status": 200, "payload": {"notes": json.loads(content)}}
        if method == "POST":
            try:
                body = json.loads(request.get("payload") or "{}")
            except ValueError:
                return {"status": 400, "payload": {"error": "body must be JSON"}}
            vehicle = str(body.get("vehicle", "")).strip()
            note = str(body.get("note", "")).strip()
            if not vehicle or not note or len(note) > MAX_NOTE_LENGTH:
                return {"status": 400, "payload": {"error": "vehicle and note are required"}}
            record = {"vehicle": vehicle, "note": note, "author": user, "created": int(time.time())}
            rest.simpleRequest(
                COLLECTION_URI, sessionKey=token, method="POST", jsonargs=json.dumps(record), raiseAllErrors=True
            )
            return {"status": 201, "payload": record}
        return {"status": 405, "payload": {"error": "method not allowed"}}
