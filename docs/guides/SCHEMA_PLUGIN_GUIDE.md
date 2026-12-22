# Schema Plugin Guide

Connie's Uploader 4.0.0 builds the image host panel with PySide6. Each plugin
describes its options in `settings_schema` and checks them in
`validate_configuration()`. The plugin can run without a window.

See the [Plugin Creation Guide](PLUGIN_CREATION_GUIDE.md) for a complete
plugin class, upload requests and response parsing.

## Example

These two methods belong inside an `ImageHostPlugin` subclass. The example
uses the service ID `example.com`.

```python
@property
def settings_schema(self):
    return [
        {
            "type": "dropdown",
            "key": "thumbnail_size",
            "label": "Thumbnail size",
            "values": ["150", "250", "500"],
            "default": "250",
            "help": "Size of the thumbnail in pixels.",
        },
        {
            "type": "checkbox",
            "key": "save_links",
            "label": "Save Links.txt",
            "default": False,
            "help": "Save raw host links beside the generated output.",
        },
    ]


def validate_configuration(self, config):
    if config.get("thumbnail_size") not in {"150", "250", "500"}:
        return ["Choose a thumbnail size of 150, 250 or 500 pixels."]
    return []
```

## Save settings separately for each host

Add a mapping for **every keyed field** to `SERVICE_ALIASES` in
[`host_settings.py`](../../frontend/modules/host_settings.py). For this
example, include the following entry in the dictionary.

```python
"example.com": {
    "thumbnail_size": "example_thumb",
    "save_links": "example_links",
},
```

In [`settings_manager.py`](../../frontend/modules/settings_manager.py), give
`example_thumb` a string schema and default `"250"`, and `example_links` a
boolean schema and default `False`. Keep existing saved keys stable when
upgrading a plugin. A saved per-host key takes priority over a plain key such
as `thumbnail_size`. Older plain keys belong to the saved service only.

[`HostSettings`](../../frontend/modules/ui_qt/settings.py) creates a page for
each discovered plugin. It reads every page when taking a snapshot, so a
missing alias can prevent saving or uploading even with another host selected.

| Method | Result |
| --- | --- |
| `preferences()` | Settings for disk, including choices on inactive host pages. |
| `configuration()` | A fresh upload snapshot with the active host's plain field names. Automatic gallery creation clears manual IDs for that upload. |
| `issues(creds)` | Plugin validation errors, credential requirements and host-specific checks shown before upload. |
| `upload_credentials(creds)` | The allowed subset of credentials declared by the active plugin. |

Keep secrets in the system keyring. Register credential controls in
[`CredentialsManager.SERVICE_CONFIGS`](../../frontend/modules/credentials_manager.py)
and list the required upload keys in plugin metadata.

## Controls

Use a unique `key` within each host, a descriptive `label` and a `default`
matching the control type. Optional `help` text becomes a tooltip on the control.

| Type | Widget | Value |
| --- | --- | --- |
| `dropdown` | `QComboBox` | The selected entry from `values`. Use strings for the entries and default. |
| `checkbox` | `QCheckBox` | A boolean. Supply an explicit `label`. |
| `text` | `QLineEdit` | A string with surrounding whitespace removed. `placeholder` supplies an input hint. |

An empty list produces a page without plugin options. Unsupported keyed field
types raise an error while the page is built. There is no manual widget fallback.

### Friendly labels for dropdowns

```python
{
    "type": "dropdown",
    "key": "thumbnail_size",
    "label": "Thumbnail size",
    "values": ["2", "5", "8"],
    "value_labels": {"2": "180 px", "5": "500 px", "8": "Original"},
    "default": "2",
}
```

Choosing **500 px** supplies `"5"` to the plugin. On restore, the control
looks for the stored value first, then a matching display label, then the
default. This allows profiles with older readable labels to load.

### Cover count and groups

```python
{
    "type": "inline_group",
    "fields": [
        {"type": "label", "text": "Auto covers"},
        {
            "type": "dropdown",
            "key": "cover_count",
            "values": [str(i) for i in range(11)],
            "default": "0",
        },
    ],
}
```

Qt flattens an `inline_group` into form rows. A `label` supplies the next
control's caption if the control has no label of its own. Unkeyed separators
and layout hints such as `width`, `color` and `advanced` have no visual effect.

Use a dropdown of numeric strings for `cover_count`. The panel converts this
specific setting to an integer. A host without that field receives zero.
Templates can use `#cover_images#` and `[for cover]...[/for]`.

### Existing gallery

```python
{
    "type": "text",
    "key": "gallery_id",
    "label": "Gallery ID",
    "default": "",
    "placeholder": "Optional",
}
```

Gallery Manager updates the visible identifier. The supported keys are
`gallery_id`, `gallery_hash` for Pixhost, `album_id` for Imgur and
`vipr_gal_id` for Vipr. Use one per host. A gallery's display name and private
upload hash belong to its matching service and ID. Test changing the ID and
clearing it after a gallery selection.

## Validation

Use `validate_configuration(config)` for field and cross-field checks.
It receives the active fields and cover count. Return a list of readable
errors, or `[]` for valid input. For example, an optional identifier can
require alphanumeric characters when present.

```python
def validate_configuration(self, config):
    gallery = config.get("gallery_id", "")
    if gallery and not gallery.isalnum():
        return ["Enter a gallery ID containing only letters and digits."]
    return []
```

This hook runs during preference and upload snapshots. Keep it fast and
free of network access. The field attributes `required`, `min`, `max` and
`validate` do not trigger validation in the Qt form. The separate
`required` flag on a credential **is** checked by `issues(creds)`.

## Upgrading and testing

1. Translate old widget values into supported fields. Remove manual rendering
   and extraction methods. Preserve saved keys and handle old display labels.
2. Confirm that each field has an alias, a compatible default and a rule in
   the settings file schema. Keep API keys and passwords out of preferences.
3. Test a fresh profile and an older profile. Change hosts, save, reopen and
   switch back. Check both the visible selection and upload configuration.
4. Check tooltips and verify invalid inputs appear in Upload Checks.

Run the focused tests from `frontend` with the development dependencies installed.

```bash
python -m pytest tests/test_plugins.py tests/test_service_settings_contract.py
python -m pytest tests_qt/test_settings.py tests_qt/test_settings_roundtrip.py
```

Related reading includes the [Architecture](../ARCHITECTURE.md) and
[Repository Layout](REPOSITORY_LAYOUT.md).
