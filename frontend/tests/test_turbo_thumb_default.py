"""Every place that falls back to a Turbo thumbnail size uses one Turbo offers."""

from modules.plugins.turbo import TurboPlugin
from modules.settings_manager import SettingsManager


def test_settings_default_is_a_turbo_size(tmp_path, monkeypatch):
    from modules import config

    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    defaults = SettingsManager().defaults
    assert defaults["turbo_thumb"] == TurboPlugin.DEFAULT_THUMBNAIL_SIZE


def test_render_default_agrees_with_plugin():
    from modules.group_output import thumbnail_size_for_service

    assert thumbnail_size_for_service("turboimagehost", {}) == TurboPlugin.DEFAULT_THUMBNAIL_SIZE
