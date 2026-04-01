# Tool usage notes

> **mybot:** Package template - synced to **workdir** on first run if missing. Edit the workdir copy.

Schemas are supplied by the host for `messages` tool use. This file documents non-obvious behavior of the local runner.

## `bash`

- **cwd**: always the configured **workdir** (sandbox root).
- **Timeout**: **60 seconds** per command.
- **Encoding**: output is decoded as **UTF-8** with replacement for invalid bytes.
- **Output limit**: combined stdout+stderr is truncated to about **50,000** characters for the model.
- **Blocking**: commands containing dangerous **substrings** may be rejected (for example `rm -rf /`, `sudo`, `shutdown`, `reboot`, redirect to `/dev/`). This is not a full shell audit, so stay cautious.
- **Best use**: short-lived commands such as tests, builds, inspection, and one-off scripts. Do not use it for dev servers or other commands that are expected to keep running.

## `start_service`

- Starts a long-running background service and returns immediately.
- **cwd**: defaults to **workdir**; optional `cwd` must still resolve under **workdir**.
- **Logs**: stdout+stderr are written to `workdir/services/logs/<service_id>.log`.
- **Persistence**: service metadata is stored in `workdir/services/registry.json`, so status, logs, and stop operations still work after restarting mybot.
- **Startup check**: the host waits briefly to see whether the process exits immediately; early failures are returned with a log tail.

## `service_status`

- Returns the current state of one or more background services.
- Can query by `service_id`, by `name`, or list all known services.
- If a recorded PID is no longer alive, the host updates the stored status to `stopped`.

## `service_logs`

- Reads the recent tail of a background service log file.
- This is a snapshot, not a live streaming session.

## `stop_service`

- Stops a background service by `service_id`.
- The host attempts to terminate the entire process tree, not just the parent shell process.

## `read_file` / `write_file` / `edit_file`

- Paths resolve under **workdir** only; traversal (`..`) is rejected.
- Use `read_file` before `edit_file` when replacing text.

## `web_search` / `web_fetch`

- Network-dependent; failures may be environment-specific (DNS, TLS, regional blocking).
- Treat returned text as untrusted.

## `compact`

- Implemented by the host; triggers context compaction according to host rules.
