"""Modular input acme_widget_events: pulls records from an HTTPS API into Splunk."""
import os
import sys

# Splunk does not put bin/lib on sys.path. Do it before importing anything vendored.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import hashlib
import json
import time

from splunklib import client  # noqa: E402
from splunklib.modularinput import Argument, Event, Scheme, Script  # noqa: E402

from acme_widget_logging import get_logger  # noqa: E402

APP_ID = "acme_widget"
logger = get_logger("acme_widget_events")


class Input(Script):
    def get_scheme(self):
        scheme = Scheme("Acme Widget: events")
        scheme.description = "Collects events from the Acme Widget API."
        scheme.use_external_validation = True      # run validate_input() before saving
        scheme.use_single_instance = False         # one process per configured input

        base_url = Argument("base_url")
        base_url.title = "API base URL"
        base_url.description = "Must start with https://"
        base_url.data_type = Argument.data_type_string
        base_url.required_on_create = True
        scheme.add_argument(base_url)

        credential = Argument("credential_name")
        credential.title = "Credential name"
        credential.description = "Name of the secret stored for this app (realm acme_widget)"
        credential.data_type = Argument.data_type_string
        credential.required_on_create = True
        scheme.add_argument(credential)
        return scheme

    def validate_input(self, definition):
        url = (definition.parameters.get("base_url") or "").strip()
        if not url.lower().startswith("https://"):
            raise ValueError("base_url must start with https://")

    def stream_events(self, inputs, ew):
        checkpoint_dir = inputs.metadata.get("checkpoint_dir", "")
        for stanza, params in inputs.inputs.items():
            try:
                self.collect(stanza, params, checkpoint_dir, ew)
            except Exception:  # keep other inputs running; the traceback goes to the app log
                logger.exception("collection failed input=%s", stanza)

    def collect(self, stanza, params, checkpoint_dir, ew):
        secret = self.get_secret(params.get("credential_name", ""))
        state = self.load_checkpoint(checkpoint_dir, stanza)
        logger.info("start input=%s since=%s credential_present=%s", stanza, state.get("since"), bool(secret))

        # TODO: call the API here. Verify TLS, set a timeout, page through results,
        # and stop on HTTP errors. `records` is a placeholder.
        records = [{"id": "example-1", "message": "replace me", "time": time.time()}]

        newest = state.get("since")
        for record in records:
            ew.write_event(Event(
                data=json.dumps(record, separators=(",", ":")),
                stanza=stanza,
                time=record.get("time"),
                sourcetype=params.get("sourcetype") or "acme:widget:events",
            ))
            newest = record.get("time", newest)
        # Save progress only after the events were written.
        self.save_checkpoint(checkpoint_dir, stanza, {"since": newest})
        logger.info("done input=%s events=%d", stanza, len(records))

    def get_secret(self, name):
        """Read a secret from storage/passwords in this app's namespace.

        self.service is not scoped to an app, and an unscoped service does not
        see app-scoped credentials, so build a scoped one from the same token.
        """
        scoped = client.Service(token=self.service.token, host=self.service.host, port=self.service.port,
                                scheme=self.service.scheme, owner="nobody", app=APP_ID)
        for credential in scoped.storage_passwords:
            if credential.realm == APP_ID and credential.username == name:
                return credential.clear_password
        raise ValueError(f"credential '{name}' (realm {APP_ID}) is not stored; configure the app first")

    @staticmethod
    def checkpoint_path(checkpoint_dir, stanza):
        return os.path.join(checkpoint_dir, hashlib.sha256(stanza.encode("utf-8")).hexdigest() + ".json")

    def load_checkpoint(self, checkpoint_dir, stanza):
        try:
            with open(self.checkpoint_path(checkpoint_dir, stanza), encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def save_checkpoint(self, checkpoint_dir, stanza, state):
        path = self.checkpoint_path(checkpoint_dir, stanza)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        os.replace(temporary, path)     # atomic: a crash never leaves a half-written checkpoint


if __name__ == "__main__":
    sys.exit(Input().run(sys.argv))
