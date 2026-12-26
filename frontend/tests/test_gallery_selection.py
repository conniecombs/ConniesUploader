# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Explicit Vipr gallery choices take precedence over older saved selections."""

import pytest

from modules.plugins.vipr import ViprPlugin

_VIPR_CREDS = {"vipr_user": "u", "vipr_pass": "p"}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("cfg", "expected"),
    [
        ({"selected_gallery_id": "111", "vipr_gallery_name": "Other", "vipr_gal_id": "222"}, "222"),
        ({"selected_gallery_id": "111", "vipr_gallery_name": "None", "vipr_gal_id": "0"}, "0"),
        ({"selected_gallery_id": "111", "vipr_gallery_name": "", "vipr_gal_id": "0"}, "0"),
        ({"gallery_id": "group1", "vipr_gallery_name": "Other", "vipr_gal_id": "222"}, "group1"),
    ],
)
def test_vipr_explicit_gallery_choice_overrides_saved_id(cfg, expected):
    spec = ViprPlugin().build_http_request("/x/a.jpg", cfg, _VIPR_CREDS)

    assert spec["multipart_fields"]["fld_id"]["value"] == expected
