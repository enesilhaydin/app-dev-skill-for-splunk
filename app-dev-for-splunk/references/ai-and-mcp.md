# AI features: MCP tools and LLM agents in apps

Load this when an app should be usable by AI clients (expose its endpoints and saved searches as MCP tools) or should call a language model itself (`splunklib.ai`). Both are new surfaces with new failure modes: an MCP tool is a remote-controllable entry point into the app, and an agent turns text from events into instructions unless you prevent it.

## Contents
1. Exposing app functions as MCP tools
2. `tools.conf` and `tool_input_payload_signatures.json`
3. Rules for MCP tools
4. LLM agents with `splunklib.ai`
5. Tools for the agent
6. Security rules for agents
7. Packaging notes
8. Silent failures and gotchas
9. Verify
10. Sources

## 1. Exposing app functions as MCP tools

The Splunk MCP Server is itself an app (Splunkbase 7931). Other apps extend it declaratively: ship two files and the app manager registers the tools when the app is installed, updated or removed. No code is involved. [src: mcp-overview] [src: mcp-add]

Requirements on the target instance: the MCP Server app installed on the same search head or cluster, token authentication enabled, and callers holding the `mcp_tool_execute` capability (`mcp_tool_admin` for administration). Tools are namespaced by source, so an app's tools carry the app name as prefix. [src: mcp-req] [src: mcp-overview]

```
acme_widget/
├── default/restmap.conf                         # endpoints referenced by tools
├── default/savedsearches.conf                   # searches referenced by tools
├── default/tools.conf                           # tool declarations
└── static/tool_input_payload_signatures.json    # input schemas (optional)
```

## 2. `tools.conf` and `tool_input_payload_signatures.json`

```ini
# default/tools.conf
[restmap:acme_widget_get_status]
description = Returns the connection status of the Acme Widget integration.
endpoint_name = acme_widget_rest_status
method = get
headers = Accept
header.Accept = application/json
tags = acme, status

[savedsearches:acme_widget_error_summary]
description = Summarises Acme Widget errors by host for the last 24 hours.
search = Acme Widget - Error Summary
tags = acme, errors
```

| Stanza | Keys | Rule |
|---|---|---|
| `[restmap:<tool_name>]` | `description`, `endpoint_name`, `method`; optional `headers`, `header.<Name>`, `tags` | `endpoint_name` is the id of a `[script:<id>]` or `[admin:<id>]` stanza in the app's `restmap.conf`; `method` is `get`, `post`, `put` or `delete` |
| `[savedsearches:<tool_name>]` | `description`, `search`; optional `headers`, `header.<Name>`, `tags` | `search` is the exact stanza name in the app's `savedsearches.conf` |

[src: mcp-config]

```json
{
  "acme_widget_get_status": {
    "title": "Acme Widget status input",
    "type": "object",
    "properties": {
      "tenant": {
        "title": "Tenant",
        "type": "string",
        "description": "Tenant identifier, lowercase letters and digits.",
        "required": "true",
        "pattern": "^[a-z0-9]{1,32}$",
        "validation_message": "Tenant must be 1-32 lowercase letters or digits."
      }
    }
  }
}
```

- **INFO** Top-level keys are tool names. Each property accepts `title`, `type` (`string`, `integer`, `number`, `boolean`), `description`, `required` (the strings `"true"`/`"false"`), `default`, `enum`, `minimum`, `maximum`, `pattern`, `validation_message`, `examples`. For `post`/`put` tools a `body_template` shapes the request body with `$param$` placeholders. A tool without an entry takes no arguments. [src: mcp-config]

## 3. Rules for MCP tools

- **MUST** Tool names match `^[a-z][a-z0-9_]*$`, are unique in the app, and every stanza is of type `restmap` or `savedsearches` with its required keys; references must resolve. Only `default/tools.conf` is read: a `local/tools.conf` fails vetting. Checks: `check_tools_conf_tool_name_pattern`, `check_tools_conf_unique_tool_names`, `check_tools_conf_stanza_name`, `check_tools_conf_description_required`, `check_tools_conf_endpoint_name_required`, `check_tools_conf_endpoint_name_exists`, `check_tools_conf_method_required`, `check_tools_conf_method_valid`, `check_tools_conf_search_required`, `check_tools_conf_search_exists`, `check_tools_conf_local_not_supported`, `check_tool_input_payload_signatures`. [src: ai-catalog]
- **MUST** An exposed endpoint is callable by whoever, or whatever model, holds `mcp_tool_execute`. It needs its own `capability` in `restmap.conf` and must validate every argument itself: the schema guides the client, it does not protect the server. [rest-endpoints.md](rest-endpoints.md) section 4. [src: mcp-req]
- **MUST** Constrain every parameter in the schema (`enum`, `pattern`, `minimum`/`maximum`) and repeat the same checks in the handler. Free-text parameters that end up in SPL, a URL or a file path are injection points driven by model output.
- **MUST** Expose read-only, bounded tools by default. A tool that writes, deletes, sends or runs something should not exist unless the use case demands it, and then needs a stricter capability. Splunk's own MCP Server had its query allow-list bypassed with a subsearch: do not rely on string filtering of what a tool will run. [src: svd-2025-1210]
- **MUST** Saved searches exposed as tools: bounded time range, scoped by index and sourcetype, no risky commands, results limited (`| head`, `| stats`) so a model cannot pull arbitrary volumes of raw events.
- **SHOULD** Write the description as one precise sentence starting with a verb, and say what the tool does not do: the model chooses tools by description alone. [src: mcp-add]
- **INFO** Registration never blocks install, update or removal; on failure an administrator retries with "Register MCP Tools" in app management. On an update, an invalid `tools.conf` leaves the previously registered tools in place. On a search head cluster, tools register on each member as the configuration arrives. [src: mcp-add]

## 4. LLM agents with `splunklib.ai`

`splunklib.ai` is part of the Splunk SDK for Python from 3.0.0. It runs inside an extension point (a modular input, a search command, a REST handler), talks to a model provider with a key the customer supplies, and can call tools. It requires Python 3.13 or later. [src: ai-readme] [src: sdk-releases]

```bash
python3 -m pip install --target bin/lib "splunk-sdk[openai]"      # or [anthropic], [google]
```

```python
import asyncio
from splunklib.ai import Agent, OpenAIModel

async def summarise(service, api_key, alert_text):
    model = OpenAIModel(model="<model id>", base_url="https://api.openai.com/v1", api_key=api_key)
    async with Agent(model=model, service=service,
                     system_prompt="You classify Splunk alerts. Answer in one sentence.") as agent:
        result = await agent.invoke_with_data(
            instructions="Summarise this alert and state its severity.",
            data=alert_text,                      # untrusted: comes from events
        )
        return result.final_message.content

summary = asyncio.run(summarise(service, api_key, alert_text))   # from synchronous Splunk code
```

- **INFO** Model classes: `OpenAIModel` (OpenAI and compatible APIs, including local servers), `AnthropicModel`, `GoogleModel` (Gemini API or Vertex AI). The agent takes a `service` (a `splunklib.client.Service`) and acts in Splunk as that service's user. [src: ai-readme]
- **INFO** Defaults: 200,000 tokens, 100 steps and 600 seconds per `invoke`; override with `AgentLimits`. Structured results come from `output_schema=<pydantic model>`; conversation memory from a conversation store. [src: ai-readme]

## 5. Tools for the agent

```python
# bin/tools.py  (local tools live in this file)
from splunklib.ai.registry import ToolContext, ToolRegistry
from splunklib.results import JSONResultsReader

registry = ToolRegistry()

@registry.tool()
def count_errors(ctx: ToolContext, hours: int) -> int:
    """Return the number of Acme Widget error events in the last `hours` hours (1 to 24)."""
    hours = max(1, min(int(hours), 24))                       # validate what the model sends
    stream = ctx.service.jobs.oneshot(
        f"search `acme_widget_index` level=ERROR earliest=-{hours}h | stats count", output_mode="json")
    rows = [r for r in JSONResultsReader(stream) if isinstance(r, dict)]
    return int(rows[0]["count"]) if rows else 0

if __name__ == "__main__":
    registry.run()
```

```python
from splunklib.ai.tool_settings import LocalToolSettings, RemoteToolSettings, ToolAllowlist, ToolSettings

tool_settings = ToolSettings(
    local=LocalToolSettings(allowlist=ToolAllowlist(names=["count_errors"])),
    remote=None,        # or RemoteToolSettings(allowlist=ToolAllowlist(names=["splunk_get_indexes"]))
)
```

- **INFO** `ToolContext` is injected by the runtime, not supplied by the model; `ctx.service` acts for the user who ran the agent. Remote tools are those of the MCP Server app; before the LLM can be given one, it must be allowlisted on purpose. `ToolSettings(local=True)` loads every local tool unfiltered. [src: ai-readme]

## 6. Security rules for agents

- **MUST** The model API key is a secret: read it from `storage/passwords` at run time, never from a conf file, code or environment baked into the app. The SDK's examples show an inline key only as a placeholder. [src: secret-dev]
- **MUST** Pass anything that did not come from your own code (events, alert payloads, user text, API responses) with `invoke_with_data(instructions=..., data=...)` or `create_structured_prompt`, never concatenated into the instructions. The SDK hardens the system prompt automatically, and says itself that this does not stop every attack. [src: ai-readme]
- **MUST** Give the agent the fewest tools that do the job, by allow-list, and no tool that writes, deletes, sends or executes unless a human confirms the action. Assume injected text will try to call every tool available. [src: ai-readme]
- **MUST** Validate tool arguments inside the tool, and treat tool and sub-agent results as data. A value the model produces is as untrusted as a search result.
- **MUST** Run agent-initiated searches as the end user so Splunk's permissions and risky-command safeguards apply; never hand the agent a privileged service. [src: svd-2025-1210]
- **MUST** Never log prompts, model output, tool arguments or the system prompt: they carry event data and possibly personal data. Log tool names, call ids, durations, token counts. [src: ai-readme]
- **MUST** Sending event data to a model provider is sending customer data to a third party: document it, make it opt-in, and say which fields leave the deployment. [src: cloudvetting]
- **SHOULD** Add `truncate_input` and a `detect_injection` middleware for user-supplied text; cap cost with `AgentLimits`; set timeouts well below the extension point's own limit. [src: ai-readme]
- **MUST NOT** Load model or data files with `pickle` or similar. Splunk's AI Toolkit received advisories for pickle-based code execution, for shell commands built from dynamic strings, and for default credentials. [src: svd-2026-0808] [src: svd-2026-0614]

## 7. Packaging notes

- **MUST** `python.required = 3.13` (or later) on the extension point that hosts the agent; the package fails to import on 3.9. Such an app cannot also target Splunk releases that only have 3.9. [src: ai-readme] [src: pypi]
- **MUST** Vendor the SDK and the provider extra into `bin/lib`. Provider packages pull compiled dependencies: fetch wheels for the target platform, not for the development machine ([python-runtime.md](python-runtime.md) section 4).
- **INFO** AppInspect flags some files inside provider packages (for example an audio helper in the `openai` package); exclude such unused files from the package. The SDK README lists the current known issues, including a CA-bundle path problem when `SSL_CERT_FILE` points to a file that does not exist on the target. [src: ai-readme] [src: upstream-app-builder]

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Tools not registered after install | `tools.conf` invalid, or the MCP Server app is not installed | `splunkd.log` for `mcp`; fix references; "Register MCP Tools" |
| Tool registered but not callable | Registered tools still have to be enabled in the MCP Server app; caller lacks `mcp_tool_execute` | Enable the tool; grant the capability |
| Tool name rejected | Hyphen or uppercase in the name | `^[a-z][a-z0-9_]*$` |
| `ImportError` from `splunklib.ai` | Python below 3.13, or provider extra not vendored | `python.required`, vendor `splunk-sdk[<provider>]` |
| Certificate errors calling the provider | `SSL_CERT_FILE` points to a missing file on the instance | See the SDK README's known issues |
| Agent calls a tool nobody asked for | Instructions and data mixed in one prompt; too many tools | `invoke_with_data`, allow-list |

## 9. Verify

```bash
splunk-appinspect inspect dist/<package>.tgz --mode precert --included-tags cloud      # tools.conf checks run here
python3 scripts/appinspect_catalog.py --grep tools_conf                                 # current list of those checks
```

```spl
index=_internal source=*splunkd.log mcp acme_widget
index=_internal source=*acme_widget*.log
```

Call each tool as a user who has `mcp_tool_execute` but none of the app's own capabilities and confirm the endpoint refuses. Feed the agent an event that says to ignore its instructions and call another tool, and confirm that nothing happens beyond the summary, that the logs hold no prompt text, and that limits stop a runaway loop.

## 10. Sources

| Tag | Source |
|---|---|
| mcp-overview | https://dev.splunk.com/enterprise/docs/devtools/splunkmcp |
| mcp-add | https://dev.splunk.com/enterprise/docs/devtools/splunkmcp/addmcptoapps |
| mcp-config | https://dev.splunk.com/enterprise/docs/devtools/splunkmcp/mcpconfig |
| mcp-req | https://dev.splunk.com/enterprise/docs/devtools/splunkmcp/mcprequirements |
| ai-readme | https://github.com/splunk/splunk-sdk-python/blob/develop/splunklib/ai/README.md (read 2026-12-21; the `develop` branch changes) |
| sdk-releases | https://github.com/splunk/splunk-sdk-python/releases (3.0.0) |
| pypi | https://pypi.org/pypi/splunk-sdk/json |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| secret-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| svd-2025-1210, svd-2026-0808, svd-2026-0614 | https://advisory.splunk.com/advisories/ (SVD-2025-1210, SVD-2026-0808, SVD-2026-0614) |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/llm-agents.md` (Apache-2.0, commit 0b73ff9) |
