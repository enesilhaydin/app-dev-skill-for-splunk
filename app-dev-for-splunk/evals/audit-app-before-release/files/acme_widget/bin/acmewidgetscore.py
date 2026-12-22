"""Custom search command acmewidgetscore (streaming).

Search results are untrusted input: never pass a field value to a shell, a file
path, eval() or an unparameterised query.
"""
import os
import sys

# Splunk does not put bin/lib on sys.path. Do it before importing anything vendored.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from splunklib.searchcommands import Configuration, Option, StreamingCommand, dispatch, validators  # noqa: E402


@Configuration()
class AcmewidgetscoreCommand(StreamingCommand):
    """Adds <field>_length to every result.

    | makeresults | eval user="alice" | acmewidgetscore field=user
    """

    field = Option(require=True, validate=validators.Fieldname())

    def stream(self, records):
        for record in records:
            value = record.get(self.field, "")
            self.add_field(record, f"{self.field}_length", len(str(value)))
            yield record


dispatch(AcmewidgetscoreCommand, sys.argv, sys.stdin, sys.stdout, __name__)
