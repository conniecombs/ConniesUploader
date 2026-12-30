# Architecture

## Desktop and upload engine

Connie's Uploader uses a single **PySide6 / Qt Widgets** desktop interface.
The application keeps the 3.x profile and system keyring. Python owns
the window, settings, plugin discovery, templates, galleries, ViperGirls
posting, host-specific requests, response parsing and output generation.
Go runs as a local sidecar and handles concurrent HTTP transport, rate
limits supplied by Python, retries, multipart streaming and cookie sessions.
The processes exchange JSON events over standard input and output.
Go still supports the `generate_thumb` command for compatibility.

TurboImageHost remains a historical service ID. Discovery skips the old
module. The desktop requires a new selection and the upload manager rejects
retired requests before preparing either upload path. The settings reader
retains host-specific fields for rollback. Template rendering can still read
old gallery and thumbnail metadata. A scheduled post with a retired message
or cover link stays pending on disk and is excluded before login and claim.
See the [upgrade guide](guides/DESKTOP.md#turboimagehost-retirement).

All five hosts use the [Python upload path](#upload-paths) introduced in
v3.2.0. Each plugin constructs a request and interprets the raw response
returned by Go. The hidden `legacy_upload_parsing` setting still allows
the sidecar to execute declarative login and parser hooks supplied by
`build_http_request()`. This setting affects transport and parsing only.

The Python/Go boundary is documented in [`TRANSPORT_CONTRACT.md`](TRANSPORT_CONTRACT.md).

## Active Services

The current auto-discovered upload plugins are:

- `imagebam.com`
- `imgur.com`
- `imx.to`
- `pixhost.cc`
- `vipr.im`

Plugin discovery is automatic through `frontend/modules/plugin_manager.py`, which scans `modules.plugins` with `pkgutil.iter_modules()`. New plugin files do not need to be registered in `frontend/modules/plugins/__init__.py`. Special/helper modules and files ending in `_legacy` are skipped.

## Runtime Flow

```text
frontend/main.py + launch_args.py
  -> modules/ui_qt/app.py          QApplication and shutdown
  -> modules/ui_qt/window.py       MainWindow and queue controls
  -> modules/ui_qt/uploads.py      UploadSession
  -> modules/upload_manager.py     host plugins and dispatch
  -> modules/sidecar.py            SidecarBridge
  -> backend/main.go, handlers.go, core/
  -> modules/ui_qt/bridge.py       UploadInbox
  -> queue model, output, history and approved posts
```

The repository launcher resolves file arguments before entering
`frontend/`. Existing Explorer commands that supply `--ui qt --` still
work. Startup shows the window and queues any supplied paths for import.
It never starts an upload from a command-line path.

### Upload sequence

1. The GUI collects selected files, service settings, template choice, gallery choice, cover selections, and optional ViperGirls targets.
2. **Check upload** validates files, credentials, gallery settings and posting targets without sending files. **Start upload** also runs these checks.
3. The selected plugin validates configuration. On the Python path it builds one resolved upload request per file. On the legacy path it builds an `HttpRequestSpec`.
4. `UploadManager` sends upload jobs to `SidecarBridge` (on the Python path after opening a transport session and running the plugin's login step).
5. The Go sidecar validates each file as it reaches a worker, applies Python-provided rate limits, executes the upload, retries transient transport failures and emits correlated progress and result events. Every job carries the run's batch ID. **Stop** sends a `cancel` for that batch. On the Python path the sidecar returns each raw response to a small worker pool for plugin parsing. The legacy path uses Go's compatibility parser.
6. Python stores results, generates template output, saves history, copies output when enabled, and queues optional ViperGirls posts.

## Upload Paths

`UploadManager._send_job()` picks the path per job: a plugin whose class defines `parse_upload_response()` uses the Python path unless the settings file has `"legacy_upload_parsing": true` (an escape hatch kept until the legacy hooks are removed; it is not shown in the window).

Python path, per `_send_job()` call (one group's covers or other files):

1. `session_open` for the batch opens an isolated cookie jar in the sidecar (`modules/transport.py` `open_transport_session`). The wait ends at once on Stop or when the sidecar process dies.
2. On the dispatch thread, `plugin.open_upload_session(transport, config, creds)` logs in and fetches tokens through an `UploadTransport` bound to that session; its return value is the job's `session_values`.
3. `plugin.build_raw_upload_request(file, config, session_values, creds)` gives each file's literal request; one `http_upload` job with `raw_response`, `session_id` and `file_requests` goes to the sidecar (one job per file, each after the previous file was parsed, when the plugin's `upload_job_options()` asks for `sequential`).
4. The sidecar streams each upload with the usual stall, response-wait and no-resend protections and reports the answer as a raw `result` plus the non-terminal status `Uploaded` (rows show "Processing").
5. The event listener hands each raw result to a 4-thread post-processing pool (`modules/upload_sessions.py`), which calls `plugin.parse_upload_response(file, response, transport, session_values, session_state)` and reports the result and `Done`, or `error: <reason>` with credentials and session values redacted. Parsers may make follow-up requests on the session; `session_state` is a per-job dict that also feeds the job's `ResultPageMatcher` (`modules/result_matcher.py`).
6. Once the sidecar finished the job and every parse is done, `session_close`.

Stop cancels the batch: the sidecar closes the batch's sessions, aborts its uploads and follow-ups, and files whose parse ends after Stop report `Cancelled`. A sidecar crash ends the files still in the sidecar and the unsent files of a sequential job; the dead process's sessions are never closed. A failed session open or login fails the group's files with the reason. Building blocks for parsers (JSON paths, templates, the B1 failure messages, HTML selection) live in `modules/upload_results.py`; their parity with the legacy Go parser is tested against the shared fixtures in `backend/core/testdata/upload_parity.json`.

## Python Responsibilities

### GUI and Workflow

Qt widgets and desktop integration live under `frontend/modules/ui_qt/`.
The other modules in this table are relative to `frontend/modules/`.

| Area | Qt modules | Supporting modules |
| --- | --- | --- |
| Window, appearance, tray and Explorer | `window.py`, `desktop.py`, `explorer.py` | `config.py` |
| File drops, scanning and previews | `imports.py`, `queue_view.py` | `queue_inputs.py`, `file_handler.py` |
| Batch selection, covers, moves and status | `queue_view.py`, `queue_actions.py`, `batches.py` | `upload_queue.py` |
| Host settings, keyring and recovery | `settings.py`, `credentials.py`, `diagnostics.py` | `host_settings.py`, `settings_manager.py`, `credentials_manager.py` |
| Upload checks and event handling | `checks.py`, `uploads.py`, `bridge.py`, `progress.py`, `feedback.py` | `upload_manager.py`, `sidecar.py`, `upload_sessions.py` |
| Templates and output recovery | `templates.py`, `uploads.py` | `template_manager.py`, `group_output.py`, `output_files.py` |
| Gallery management | `galleries.py` | `gallery_service.py`, `gallery_cache.py`, `upload_galleries.py` |

The queue is a `QTreeView` backed by a `QAbstractItemModel`. Delegates
paint individual rows. A worker scans files and decodes scaled previews
directly with Qt's `QImageReader`.
Queued signals deliver rows and images to the GUI thread. The import
token keeps late previews from populating a replacement queue.

`UploadInbox` combines the manager's result and progress streams into a
single ordered queue. A queued Qt signal drains up to 512 events at a time.
Each run has a generation number. Clearing the queue retires that generation,
so a late event cannot update a re-added file with the same path.

Row states are `pending`, `queued`, `uploading`, and the terminal states
`success`, `failed` and `cancelled`. A row counts toward batch completion
the first time it enters a terminal state. An error event after `Failed`
can refine the reason. The intermediate `Uploaded` event shows as
**Processing** while the plugin parses the host's response. **Stop** sets
the cancel flag and the run finishes when every row is terminal.
**Start upload** and **Retry failed** stay disabled during uploads and
finalization.

### Plugins

Plugins live in `frontend/modules/plugins/` and inherit from `ImageHostPlugin`.

Recommended plugin responsibilities:

- `id`, `name`, and `metadata`
- `settings_schema` for declarative service settings
- `validate_configuration()` for service-specific validation
- Python upload path: `build_raw_upload_request()` and `parse_upload_response()`, plus `open_upload_session()` for a login or token step and `upload_job_options()` for `{"sequential": True}`
- `build_http_request()` for the legacy path (kept by migrated plugins as the `legacy_upload_parsing` fallback)
- `prepare_group()` when a service needs per-batch setup such as gallery creation
- `finalize_batch()` when a service needs post-upload finalization

Legacy `initialize_session()` and `upload_file()` hooks remain for compatibility. New upload services should use schema settings plus the Python upload path; the steps are in "How to migrate a host" in [`plans/V3_2_0_PYTHON_UPLOAD_PARSING_DESIGN.md`](plans/V3_2_0_PYTHON_UPLOAD_PARSING_DESIGN.md). New non-upload workflows should use raw sidecar transport requests and parse/validate responses in Python.

### Templates and Output

`frontend/modules/template_manager.py` stores custom templates at `~/.conniesuploader/templates.json` and migrates legacy `user_templates.json` files automatically.

The editor and batch dialogs show up to 12 sample images. Conditions on
`#image_count#` use the full batch count. Final rendering includes the
whole batch. If only a links file failed, saving again writes the missing
file without repeating the upload or duplicating saved output.

The template engine supports the following features.

- Basic placeholders such as `#url#`, `#thumb_url#`, `#all_images#`
- Batch/service/thread placeholders such as `#batch_name#`, `#folder_size#`, `#service#`, `#thread_name#`, `#thread_id#`
- Nested `[if placeholder]...[/if]` conditionals
- `[for image]...[/for]` loops
- `[for cover]...[/for]` loops
- Separator options for loop output
- Automatic multi-cover output through `#cover_images#`

### Gallery Manager

IMX upload entry points require saved username/password in addition to the API transport key. Gallery service operations require an API key, including listing, sync, creation, and deletion; manual website cookies do not bypass that application requirement. First-image creation also enforces the upload policy.

IMX automatic galleries use `modules/imx_api.py` to upload the first batch image once with `create_gallery=1`. `prepare_group()` returns that completed upload in its context; UploadManager emits its result and sends only the remaining images through the Go sidecar with the returned gallery ID. This synchronous first request uses a bounded timeout and is never automatically retried, because a repeated request creates another gallery. Gallery Manager uses the same API helper with a user-selected first image. Website listing/deletion remain separate, verify login explicitly, and report Anubis challenges as `browser_required`.

The Gallery Manager UI is backed by service/plugin code and normalized gallery records:

```python
{
    "service": "pixhost.cc",
    "id": "...",
    "name": "...",
    "url": "...",
    "upload_hash": "...",
    "raw": {...}
}
```

Gallery list/create flows distinguish unsupported service, missing credentials, login failure, parse failure, empty lists, and cached fallback results. Recent gallery data, pinned state, and last-used timestamps are stored at `~/.conniesuploader/gallery_cache.json`.

### ViperGirls Posting

`modules/viper_storage.py` protects the targets, history and schedule
files with one storage lock. `modules/viper_client.py` handles titles,
login, replies and scheduling through the sidecar. The dialogs live in
`ui_qt/viper.py`, `ui_qt/viper_posts.py` and `ui_qt/scheduled.py`. The
`modules/viper_api.py` compatibility facade re-exports storage and client
functions. Tests must patch the owning module.

- Saved targets: `~/.conniesuploader/saved_threads.json`
- Posting history: `~/.conniesuploader/posting_history.json`
- Scheduled posts: `~/.conniesuploader/scheduled_posts.json`
- Thread IDs are parsed and validated before upload when posting is selected.
- **Start upload** and **Retry failed** require confirmation for targeted batches. The dialog shows the batch, target, thread ID and sample text.
- History rows can copy post text, copy errors, and open target threads.

`PostingPlan` captures the approved destinations and credentials. Once
uploads, saves and gallery finalization complete, it queues eligible
replies for `AutoPoster` in the original batch order. Editing or deleting
a saved target clears batch assignments that no longer map to the same
thread. Python reads the live reply form, sets the message and title,
and sends the resolved request via the Go transport. Replies use
`literal_values` and disable transport retries. A lost session allows
one re-login.

Scheduled posting starts **off** at every launch. Enabling **Tools → Run
scheduled posts** can send overdue posts immediately. While enabled,
the scheduler checks pending records periodically and records each
result under the shared storage lock.

## Go Responsibilities

### Sidecar Process

The Go sidecar is built as `uploader.exe` on Windows and `uploader` on Linux/macOS. In packaged releases, users normally never see it because PyInstaller bundles it inside the final executable.

Go owns:

- JSON event handling from Python
- Worker pool execution
- Python-provided rate limits and generic fallback limits
- Transport retry behavior
- Multipart upload construction
- Generic HTTP request execution (uploads and standalone requests)
- Batch cancellation (`cancel` action keyed by `batch_id`), which also closes the batch's transport sessions
- Cookie/session mechanics, including an on-demand cookie reset for logins and isolated transport sessions (`session_open` / `session_close`, reaped after 30 idle minutes)
- Raw upload responses (`raw_response`) for the Python upload path
- Thumbnail generation, capped at 50 megapixels
- Parser, pre-request and batch-resolution support for the legacy upload setting

Go does **not** contain any host-specific knowledge. All service-specific behavior is defined by Python modules and plugins.

### Generic HTTP Runner

The generic runner supports the following actions.

**`http_upload`** — File upload with multipart construction:
- Raw mode (`raw_response`): one literal request per file from `file_requests`, sent on the job's transport session (`session_id`), answered with the raw `response_body`, `status_code` and `final_url` whatever the status; `sequential` uploads the files one at a time in list order
- Legacy mode: upload request specs with parser hooks from Python plugins, shared cookies for login/session workflows, and response-parser compatibility for result events
- Correlated request IDs so stale sidecar events do not satisfy the wrong upload

**`http_request`** — Standalone (non-file) HTTP requests:
- One resolved HTTP request per Python call
- Form-encoded POST requests
- Cookie reuse through the sidecar cookie jar, or through a transport session's own jar with `generic_spec.session_id`
- Optional raw `response_body`, `status_code`, and `final_url` return fields
- Python-owned response parsing and success/failure decisions

**`session_open` / `session_close`** — Isolated transport sessions: a cookie jar of their own and a client that shares the global transport. Run on the request pool.

**`http_batch_resolve`** — Deferred batch result polling compatibility:
- Polls a result page with configurable delays
- Extracts per-file links using regex patterns
- Matches extracted links to original filenames

Regex selectors are supplied by plugin code. They should be compiled with graceful errors rather than process panics; this remains a fault-tolerance hardening item when touching the Go parser.

## Data Storage

| Data | Location |
| --- | --- |
| App settings | `~/.conniesuploader/user_settings.json` |
| Credentials | System keyring |
| Session output | User-selected directory, initially `Output/` in the working directory |
| Persistent output history | `~/.conniesuploader/history/` |
| Templates | `~/.conniesuploader/templates.json` |
| Legacy settings/templates | repo-local `user_settings.json` and `user_templates.json` migrated automatically |
| Gallery cache/pins/last used | `~/.conniesuploader/gallery_cache.json` |
| ViperGirls targets | `~/.conniesuploader/saved_threads.json` |
| ViperGirls posting history | `~/.conniesuploader/posting_history.json` |
| ViperGirls scheduled posts | `~/.conniesuploader/scheduled_posts.json` |
| Session activity | In memory only for the current app session |
| Runtime crash logs | `crash_log*.log` |

Files under `~/.conniesuploader/` are user data and should not be committed. Generated build/test output such as `build/`, `dist/`, `htmlcov/`, `.coverage`, `uploader`, and `uploader.exe` should also stay out of source control.

## Security Model

Current strengths:

- Credentials are stored through the operating system keyring.
- Credentials are passed to the sidecar through local stdin events, not CLI arguments.
- Each upload job carries only the credentials its plugin declares in `metadata["credentials"]`; other services' passwords and keys never reach the sidecar.
- TLS verification remains enabled.
- Python supplies host-specific sidecar rate limits for upload and forum posting paths.
- User JSON files use atomic-save/recovery patterns where practical.

Known hardening opportunities:

- Continue tightening Go-side file validation (paths are validated per file; the shared 100 MB cap and regular-file checks remain, see `TRANSPORT_CONTRACT.md`).
- Replace any `regexp.MustCompile()` path that can receive plugin-provided patterns with `regexp.Compile()` and graceful error returns.
- Retire the legacy Go parser compatibility by moving upload sessions and response parsing into Python ([`plans/V3_2_0_PYTHON_UPLOAD_PARSING_DESIGN.md`](plans/V3_2_0_PYTHON_UPLOAD_PARSING_DESIGN.md)). Every host uses the Python path since v3.2.0; the Go hooks are removed (milestone M5) once a release has shipped without parsing regressions.
- Consider stricter plugin trust/sandboxing if third-party plugin loading becomes a supported user feature.

## Performance Characteristics

- **Worker count** is limited to 1–16.
- **Thread limit** is limited to 1–10.
- The sidecar streams files rather than loading whole uploads into memory.
- Large batches are supported, with Python doing UI-friendly queue/progress updates and Go handling concurrent network work.
- Thumbnail preview generation is intentionally separate from upload execution.

## Testing Strategy

Current coverage includes both Python and Go tests:

- `cd frontend && python -m pytest tests/ tests_qt/ -v`
- `python -m unittest discover -s scripts/maintenance/tests -v`
- `cd backend && go test ./...`
- `cd backend && go vet ./...`
- `cd frontend && flake8 main.py modules/ --max-line-length=120 --ignore=E203,E501,W503 --exclude=__pycache__`
- `cd frontend && black --check .`
- CI also runs `govulncheck`, `pip-audit`, and Go/Python linting.

Important tested areas include plugin discovery, schema rendering, settings validation, sidecar behavior, template parsing/migration, Gallery Manager normalization/cache behavior, ViperGirls target/history behavior, upload preflight checks, build contracts, and Go-side upload helpers.

The Qt tests use real widgets through `pytest-qt` and default to the
offscreen Qt platform. Local host fixtures exercise the Go engine,
saved output, cancellation, restart and retry. Check clipboard exchange,
native dialogs, tray behavior, screen readers and file drops on an
interactive desktop as well.

All builders call [package_app.py](../scripts/maintenance/package_app.py).
It verifies the embedded engine, five plugins, Qt Widgets and the native
platform driver against PyInstaller's archive. Legacy UI modules and
Tcl/Tk runtime files cause verification to fail.

## Adding a New Service

Preferred path:

1. Create `frontend/modules/plugins/yourservice.py`.
2. Subclass `ImageHostPlugin`.
3. Add `id`, `name`, `metadata`, and `settings_schema`.
4. Implement `validate_configuration()` if the schema cannot express all rules.
5. Implement `build_raw_upload_request()` and `parse_upload_response()` (plus `open_upload_session()` if the host needs a login or token); see "How to migrate a host" in the v3.2.0 design.
6. Add focused tests for config validation, the generated request, and the parser on recorded host answers.
7. Add the plugin to the package verification list and its tests. Run
   `cd frontend && python -m pytest tests/ tests_qt/ -v` and
   `cd backend && go test ./...` from the repository root.

Only add Go code for generic transport capability. Host parsing, website decisions, and response interpretation belong in Python.

## Roadmap

Near-term hardening:

- Gracefully handle malformed plugin regex patterns in Go.
- Add Go-side path bounds validation for upload file paths.
- Remove the legacy Go parser hooks and the `legacy_upload_parsing` setting (design milestone M5) after v3.2.0 has shipped without parsing regressions.
- Keep documentation and screenshots synchronized with the current UI.
- Consider stricter plugin trust/sandboxing if third-party plugin loading becomes a supported user feature.

The current architecture is production-usable and plugin-driven. The Go sidecar is host-agnostic transport code; legacy upload parser hooks remain only as compatibility scaffolding.
