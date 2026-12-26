# Plugin Creation Guide

In Connie's Uploader 4.0.0, a Python plugin supplies metadata, settings,
request data and response parsing. PySide6 builds the settings panel. The
bundled Go sidecar handles concurrent HTTP transport.

Use this guide to add a host, maintain upload behavior or debug a request.
See the [Schema Plugin Guide](SCHEMA_PLUGIN_GUIDE.md) for the supported
controls, persistence and validation rules.

## Current Architecture

```text
frontend/modules/plugins/<service>.py
  -> ImageHostPlugin metadata/settings_schema/validation
  -> open_upload_session() and build_raw_upload_request() for each job
  -> UploadManager sends resolved requests to the Go sidecar
  -> Go sidecar executes transport and emits correlated events
  -> parse_upload_response() returns an UploadResult for each file
  -> Python generates output templates and optional ViperGirls posts
```

The sidecar supports the following transport and compatibility features.

- Multipart uploads.
- Legacy upload pre-request and follow-up request chains.
- Cookie sessions.
- Legacy dynamic values extracted from earlier upload responses.
- Header/form/body template substitution.
- Legacy JSON, HTML selector, and regex extraction for upload result compatibility.
- URL and thumbnail templates.
- Retry and rate limiting.
- Correlated request IDs so concurrent uploads do not consume the wrong result.
- Raw `http_request` execution with optional response body, status code, and final URL return fields.
- `http_batch_resolve` polling for deferred result pages.

Python should own new website-specific parsing and success/failure decisions. Use Go for transport mechanics and keep service-specific behavior in the plugin or service layer.

## Active Plugin Examples

All six shipped plugins parse upload responses in Python.

- `frontend/modules/plugins/imagebam.py`
- `frontend/modules/plugins/imgur.py`
- `frontend/modules/plugins/imx.py`
- `frontend/modules/plugins/pixhost.py`
- `frontend/modules/plugins/turbo.py`
- `frontend/modules/plugins/vipr.py`

## Plugin Discovery

[`PluginManager`](../../frontend/modules/plugin_manager.py) scans
`modules.plugins` and instantiates concrete `ImageHostPlugin` subclasses
defined in each module. It skips `__init__`, `base`, `helpers` and modules
ending in `_legacy`. Give the class a unique, stable ID and a constructor that
can be called without arguments. Restart the app or call `reload_plugins()`
in tests.

Discovery registers the class. To integrate a service into the desktop app,
register its settings aliases and any keyring fields as described below.

## Minimal Plugin

This fictional service accepts a file and a thumbnail size and returns JSON.
The example uses the same resolved request for both parsing paths.

```python
from typing import Any, Dict, List

from ..config import APP_VERSION
from ..upload_results import json_parser_options, parse_json_upload
from . import helpers
from .base import ImageHostPlugin


class ExamplePlugin(ImageHostPlugin):
    @property
    def id(self) -> str:
        return "example.com"

    @property
    def name(self) -> str:
        return "Example"

    @property
    def metadata(self) -> Dict[str, Any]:
        return {
            "version": APP_VERSION,
            "author": "Your Name",
            "description": "Upload images to Example",
            "website": "https://example.com",
            "implementation": "python",
            "features": {
                "galleries": False,
                "covers": False,
                "authentication": "required",
                "direct_links": True,
                "custom_thumbnails": True,
            },
            "credentials": [
                {
                    "key": "example_api_key",
                    "label": "API Key",
                    "required": True,
                    "secret": True,
                    "description": "Example API key",
                }
            ],
            "limits": {
                "max_file_size": 10 * 1024 * 1024,
                "allowed_formats": [".jpg", ".jpeg", ".png", ".gif", ".webp"],
                "rate_limit": "Sidecar rate limited",
            },
        }

    @property
    def settings_schema(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "dropdown",
                "key": "thumbnail_size",
                "label": "Thumbnail Size",
                "values": ["150", "250", "500"],
                "default": "250",
                "help": "Host thumbnail size in pixels.",
            },
            {
                "type": "checkbox",
                "key": "save_links",
                "label": "Save Links.txt",
                "default": False,
            },
        ]

    def validate_configuration(self, config: Dict[str, Any]) -> List[str]:
        errors = []
        if config.get("thumbnail_size") not in {"150", "250", "500"}:
            errors.append("Thumbnail Size must be one of 150, 250, or 500.")
        return errors

    def build_http_request(
        self,
        file_path: str,
        config: Dict[str, Any],
        creds: Dict[str, Any],
    ) -> Dict[str, Any]:
        api_key = creds.get("example_api_key", "")
        if not api_key:
            raise ValueError("Example API Key is required.")

        return {
            "url": "https://api.example.com/upload",
            "method": "POST",
            "headers": {
                "X-API-Key": api_key,
            },
            "multipart_fields": {
                "file": {"type": "file", "value": file_path},
                "thumbnail_size": {
                    "type": "text",
                    "value": str(config.get("thumbnail_size", "250")),
                },
            },
            "response_parser": self._parser(),
        }

    @staticmethod
    def _parser():
        return {
            "type": "json",
            "url_path": "data.viewer_url",
            "thumb_path": "data.thumb_url",
            "status_path": "status",
            "success_value": "success",
        }

    def build_raw_upload_request(self, file_path, config, session_values, creds):
        spec = self.build_http_request(file_path, config, creds)
        return helpers.raw_request_from_spec(spec)

    def parse_upload_response(
        self, file_path, response, transport, session_values, session_state
    ):
        return parse_json_upload(
            response,
            file_path=file_path,
            secrets=session_state.secrets,
            **json_parser_options(self._parser()),
        )

    def initialize_session(self, config: Dict[str, Any], creds: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    def upload_file(self, file_path, group, config, context, progress_callback):
        raise NotImplementedError("This plugin uses build_http_request().")
```

`initialize_session()` and `upload_file()` are abstract methods. The example
implements them to satisfy the base class. UploadManager selects the Python
path when the plugin overrides `parse_upload_response()`.

1. Override `open_upload_session(transport, config, creds)` if the service
   needs login, tokens or other values shared by a job. The default returns
   an empty dictionary.
2. Return a fully resolved request from `build_raw_upload_request()`. Include
   exactly one multipart file field and use literal text for other fields.
   Only reuse `helpers.raw_request_from_spec()` if there are no placeholders,
   dynamic fields or pre-requests to resolve.
3. Return an `UploadResult` from `parse_upload_response()`. Success requires
   a nonempty viewer URL and no error. Use the supplied transport for
   follow-up requests on the same session. Keep secrets out of errors.

The hidden `legacy_upload_parsing` setting forces the Go compatibility path
for all services. Retain `build_http_request()` and test its parser spec
alongside the Python path. The [transport contract](../TRANSPORT_CONTRACT.md)
describes the sidecar protocol.

## Metadata

Metadata is used for user guidance, validation, feature detection, and diagnostics.

Bundled plugins import `APP_VERSION` from `modules.config` to report the application version. The following example describes a service that requires a username and password.

```python
{
    "version": APP_VERSION,
    "author": "Maintainer",
    "description": "Upload images to Service",
    "website": "https://service.example",
    "implementation": "python",
    "priority": 50,
    "features": {
        "galleries": True,
        "covers": True,
        "authentication": "required",
        "direct_links": True,
        "custom_thumbnails": True,
    },
    "credentials": [
        {
            "key": "service_user",
            "label": "Username",
            "required": True,
            "secret": False,
        },
        {
            "key": "service_pass",
            "label": "Password",
            "required": True,
            "secret": True,
        },
    ],
    "limits": {
        "max_file_size": 50 * 1024 * 1024,
        "allowed_formats": [".jpg", ".jpeg", ".png", ".gif", ".webp"],
        "rate_limit": "2 requests/second",
    },
}
```

Keep credential keys stable. The upload manager filters credentials using
the plugin's metadata. Register matching fields and keyring identifiers in
`CredentialsManager.SERVICE_CONFIGS` for the desktop credential editor.
Use `"show": "*"` in the credential field to mask a secret. Never save real
credentials in plugin preferences.

## Settings Schema

Declare settings using `dropdown`, `checkbox` and `text` controls. Qt reads
the active host's fields and calls `validate_configuration()` for service
rules. Add a per-host mapping for every field to `SERVICE_ALIASES` in
[`host_settings.py`](../../frontend/modules/host_settings.py). For the example
above, map `thumbnail_size` to `example_thumb` and `save_links` to
`example_links` under `example.com`. Update `SettingsManager` defaults and
schema to match. See the [Schema Plugin Guide](SCHEMA_PLUGIN_GUIDE.md) for
cover counts, gallery IDs and how to preserve older profiles.

## Upload compatibility

The sections below describe the Go parser spec used by
`build_http_request()`. Pre-requests, dynamic substitutions and parser
directives apply to that compatibility path. On the Python path, resolve
tokens in the session and parse the server response in Python.

## HTTP Request Spec

`build_http_request()` returns a dictionary matching the Go `HttpRequestSpec` shape.

```python
{
    "url": "https://example.com/upload",
    "method": "POST",
    "headers": {},
    "pre_request": None,
    "multipart_fields": {
        "file": {"type": "file", "value": file_path},
    },
    "response_parser": {
        "type": "json",
        "url_path": "url",
        "thumb_path": "thumb",
    },
}
```

The spec accepts the following top-level fields.

| Field | Purpose |
| --- | --- |
| `url` | Upload endpoint. Supports `{placeholder}` substitution. |
| `method` | Usually `POST`. The sidecar supplies defaults for omitted values. |
| `headers` | Request headers. Values support `{placeholder}` substitution. |
| `pre_request` | Optional login/session/token setup. |
| `multipart_fields` | File/text/dynamic fields for the multipart upload. |
| `response_parser` | How the sidecar extracts final image and thumbnail URLs. |

## Pre-Requests

For upload compatibility, existing plugins may still use pre-requests for login, cookies, CSRF tokens, upload tokens, or dynamic endpoints.

```python
"pre_request": {
    "action": "get_login_page",
    "url": "https://example.com/login",
    "method": "GET",
    "headers": {},
    "form_fields": {},
    "use_cookies": True,
    "extract_fields": {
        "csrf_token": "input[name='_token']",
    },
    "response_type": "html",
    "follow_up_request": {
        "action": "submit_login",
        "url": "https://example.com/login",
        "method": "POST",
        "headers": {},
        "form_fields": {
            "_token": "{csrf_token}",
            "username": creds.get("example_user", ""),
            "password": creds.get("example_pass", ""),
        },
        "use_cookies": True,
        "extract_fields": {
            "upload_token": "token",
        },
        "response_type": "json",
    },
}
```

Values extracted from one pre-request are available to later follow-up requests, headers, form fields, multipart fields, and the upload URL.

Use `"use_cookies": True` for every request in a login/session chain that should share cookies.

For new non-upload workflows such as gallery listing, gallery creation, ViperGirls login, or forum posting, prefer `frontend/modules/transport.py`. Send one resolved `http_request` at a time, ask Go for `response_body`, `status_code`, and `final_url` when needed, then parse and validate the response in Python.

## Multipart Fields

The compatibility spec supports three field types.

| Type | Meaning |
| --- | --- |
| `file` | Streams the upload file. |
| `text` | Sends literal text after placeholder substitution. |
| `dynamic` | Sends an extracted value by key, falling back to placeholder substitution. |

The following request includes both text and a dynamic field.

```python
"multipart_fields": {
    "file": {"type": "file", "value": file_path},
    "folder_id": {"type": "text", "value": config.get("gallery_id", "")},
    "upload_token": {"type": "dynamic", "value": "upload_token"},
}
```

## Response Parsing

### JSON responses

```python
"response_parser": {
    "type": "json",
    "status_path": "status",
    "success_value": "success",
    "url_path": "data.image_url",
    "thumb_path": "data.thumbnail_url",
}
```

### HTML responses

```python
"response_parser": {
    "type": "html",
    "url_path": "input[name='link_url']",
    "thumb_path": "input[name='thumb_url']",
}
```

### Regex extraction

```python
"extract_fields": {
    "endpoint": "regex:uploadEndpoint\\s*=\\s*['\"]([^'\"]+)['\"]",
}
```

The sidecar reports an error for malformed regular expressions.

### URL templates

```python
"response_parser": {
    "type": "json",
    "url_template": "https://example.com/i/{id}/{filename}",
    "thumb_template": "https://example.com/t/{id}_{basename}.jpg",
}
```

Template tokens can come from JSON data or file information.

- `{filename}`
- `{basename}`
- `{ext}`
- `{extension}`
- `{dot_ext}`

## Dynamic Endpoints

If a pre-request extracts a value named `endpoint`, the sidecar can resolve it against the upload URL.

```python
"pre_request": {
    "action": "discover_endpoint",
    "url": "https://example.com/",
    "method": "GET",
    "use_cookies": True,
    "extract_fields": {
        "endpoint": "form#uploadForm",
    },
    "response_type": "html",
},
"url": "https://example.com/upload?upload_id={upload_id}",
```

If `endpoint` is relative, Go resolves it against the configured upload URL and preserves the upload query string when appropriate.

You can also reference a dynamic value directly in the upload URL.

```python
"url": "{upload_url}",
```

## Gallery Hooks

Use `prepare_group()` when a plugin needs per-batch gallery setup before files upload.

Common tasks include the following.

- Create one gallery per folder.
- Resolve a configured gallery name into an upload hash.
- Store gallery context for all files in the batch.

If a service needs post-upload work, wire it into upload completion and
cancellation. For example, [Qt uploads](../../frontend/modules/ui_qt/uploads.py)
calls `finalize_pixhost_galleries()` before posting. The base class
`finalize_batch()` hook is not called automatically.

Parse gallery responses in the gallery service and return normalized records to Gallery Manager.

## Covers

There are two ways to select covers.

- Service settings can auto-select the first N files as covers.
- Users can manually mark one or more files as covers in the queue.

Templates support the following cover tokens.

- `#cover_image#` for the next selected cover each time it appears.
- `#cover_images#` for all selected covers.
- `[for cover]...[/for]` for custom per-cover output.
- `#cover_count#` for the number of selected covers.

Upload code applies host-specific maximum thumbnail settings for selected covers so generated cover BBCode can use the largest supported host thumbnail while normal images keep the user-selected thumbnail size.

## Error Handling

Validate credentials before sending requests. Report actionable failures in
plain language, such as “Enter the API key in Credentials.” Use safe defaults
like `str(config.get("thumbnail_size", "250"))` for optional settings.
Test missing credentials, invalid gallery IDs, oversized files and rejected
requests. Keep sensitive headers and response data out of user-facing errors.

## Tests

Include these checks in the plugin tests.

- Plugin discovery loads the new plugin.
- Metadata includes expected features and credentials.
- Schema renders/extracts expected keys.
- Validation reports missing credentials/config.
- Raw upload requests contain the resolved URL, headers and multipart values.
- The Python parser accepts valid fixtures and rejects failed responses and missing links.
- `build_http_request()` preserves the compatibility spec for the same upload.
- Gallery create/list behavior normalizes records and distinguishes empty, missing credentials, login failure, parse failure, and unsupported service states.
- Cover settings and thumbnail overrides behave correctly.

Run these commands from the repository root.

```bash
(cd frontend && python -m pytest tests tests_qt -v)
(cd backend && go test ./...)
(cd backend && go vet ./...)
```

For packaging changes, verify the build contract as well.

```bash
(cd frontend && python -m pytest tests/test_build_contract.py -v)
```

## Manual Debugging

1. Run from source with a built sidecar.

```bash
cd backend
go build -ldflags="-s -w" -o ../uploader .
cd ..
cd frontend
python main.py
```

On Windows, use the executable suffix.

```powershell
cd backend
go build -ldflags="-s -w" -o ../uploader.exe .
cd ..
cd frontend
python main.py
```

2. Upload one small file.
3. Verify the plugin loaded without startup errors in the terminal or `crash_log.log`.
4. Verify the Activity panel records the upload progress/result/error events.
5. If using sessions, test invalid credentials before testing valid credentials.

## Packaging Notes

[`package_app.py`](../../scripts/maintenance/package_app.py) collects
`modules.plugins` with PyInstaller's `--collect-submodules` option. When
adding a bundled service, extend the plugin list in `verify_package()` and
the corresponding build-contract tests. Check that the packaged app
discovers the same services as a source run.

## Checklist

- [ ] Plugin file added under `frontend/modules/plugins/`.
- [ ] Class inherits from `ImageHostPlugin`.
- [ ] `id` is unique and stable.
- [ ] `metadata` describes credentials, features, and limits.
- [ ] Every keyed field has a settings alias and a matching persisted type.
- [ ] `validate_configuration()` covers service-specific rules.
- [ ] `build_http_request()` works for one-file uploads.
- [ ] Gallery hooks are implemented if the service supports galleries.
- [ ] Cover behavior is tested if the service supports covers.
- [ ] Missing/invalid credentials produce clear errors.
- [ ] Tests cover request shape and validation.
- [ ] Package verification includes the plugin if it should ship.
- [ ] README/user docs are updated for user-visible service behavior.

## Related Docs

- [Schema Plugin Guide](SCHEMA_PLUGIN_GUIDE.md)
- [Architecture](../ARCHITECTURE.md)
- [Build Troubleshooting](BUILD_TROUBLESHOOTING.md)
- [Repository Layout](REPOSITORY_LAYOUT.md)
