import json
from unittest.mock import Mock

from modules.gallery_cache import GalleryCache
from modules.gallery_service import (
    GalleryRecord,
    GalleryService,
    GalleryStatus,
    normalize_gallery_record,
    parse_imagebam_gallery_options,
    parse_imx_gallery_html,
    parse_pixhost_gallery_import,
    parse_vipr_gallery_html,
)


class FakeBridge:
    def __init__(self, response=None, responses=None):
        self.response = response
        self.responses = list(responses or [])
        self.calls = []

    def request_sync(self, payload, timeout=0):
        self.calls.append((payload, timeout))
        if self.responses:
            return self.responses.pop(0)
        return self.response


class FakeResponse:
    def __init__(self, text="", status_code=200, url="https://imx.to/"):
        self.text = text
        self.status_code = status_code
        self.url = url


class FakeImxSession:
    def __init__(self):
        self.headers = {}
        self.cookies = Mock()
        self.get_calls = []
        self.post_calls = []

    def get(self, url, timeout=0):
        self.get_calls.append((url, timeout))
        return FakeResponse(
            '<a href="/logout.php">Log out</a>' if url.endswith("/dashboard") else "", url=url
        )

    def close(self):
        pass

    def post(self, url, data=None, timeout=0):
        self.post_calls.append((url, dict(data or {}), timeout))
        if url.endswith("/login.php"):
            return FakeResponse("Welcome johngrimm", url="https://imx.to/user/dashboard")
        return FakeResponse("", url="https://imx.to/user/gallery/edit?id=abc123")


class FakePagedImxSession(FakeImxSession):
    def __init__(self, pages):
        super().__init__()
        self.pages = pages

    def get(self, url, timeout=0):
        self.get_calls.append((url, timeout))
        if url == "https://imx.to/user/dashboard":
            return FakeResponse('<a href="/logout.php">Log out</a>', url=url)
        if url == "https://imx.to/login.php":
            return FakeResponse("", url=url)
        page = "1"
        if "page=" in url:
            page = url.split("page=", 1)[1].split("&", 1)[0]
        return FakeResponse(self.pages.get(page, ""), url=url)


def test_normalize_gallery_record_uses_standard_shape_and_service_url():
    record = normalize_gallery_record(
        "pixhost.cc",
        {
            "gallery_hash": "abc123",
            "gallery_name": "Release Gallery",
            "gallery_upload_hash": "upload456",
            "extra": "kept",
        },
    )

    assert record.service == "pixhost.cc"
    assert record.id == "abc123"
    assert record.name == "Release Gallery"
    assert record.url == "https://pixhost.cc/gallery/abc123"
    assert record.upload_hash == "upload456"
    assert record.raw["extra"] == "kept"


def test_normalize_gallery_record_rewrites_legacy_pixhost_service_and_url():
    record = normalize_gallery_record(
        "pixhost.to",
        {
            "gallery_hash": "abc123",
            "gallery_name": "Legacy Gallery",
            "gallery_url": "https://pixhost.to/gallery/abc123",
        },
    )

    assert record.service == "pixhost.cc"
    assert record.url == "https://pixhost.cc/gallery/abc123"


def test_parse_pixhost_gallery_import_accepts_url_or_hash():
    from_url = parse_pixhost_gallery_import(
        "https://pixhost.cc/gallery/AbC123?utm=ignored",
        "Imported Gallery",
    )
    from_hash = parse_pixhost_gallery_import("xyz789")

    assert from_url == GalleryRecord(
        service="pixhost.cc",
        id="AbC123",
        name="Imported Gallery",
        url="https://pixhost.cc/gallery/AbC123",
        raw={
            "gallery_hash": "AbC123",
            "gallery_name": "Imported Gallery",
            "gallery_url": "https://pixhost.cc/gallery/AbC123",
            "source": "imported",
        },
    )
    assert from_hash.id == "xyz789"
    assert from_hash.name == "xyz789"
    assert from_hash.url == "https://pixhost.cc/gallery/xyz789"
    assert (
        parse_pixhost_gallery_import("https://pixhost.to/gallery/Legacy1").url
        == "https://pixhost.cc/gallery/Legacy1"
    )
    assert parse_pixhost_gallery_import("https://pixhost.cc/not-a-gallery/abc") is None


def test_parse_imx_gallery_html_supports_plain_and_icon_wrapped_names():
    html = """
    <a href="/g/ABC123"><i>First Gallery</i></a>
    <a href="https://imx.to/g/DEF456">Second Gallery</a>
    """

    records, candidates = parse_imx_gallery_html(html)

    assert candidates == 2
    assert records == [
        {
            "id": "ABC123",
            "name": "First Gallery",
            "url": "https://imx.to/g/ABC123",
        },
        {
            "id": "DEF456",
            "name": "Second Gallery",
            "url": "https://imx.to/g/DEF456",
        },
    ]


def test_parse_imx_gallery_html_supports_account_gallery_table():
    html = """
    <table>
      <tr>
        <td><a href="/g/sz0s">untitled gallery</a></td>
        <td>sz0s</td>
        <td><a href="/user/gallery/manage?id=sz0s">manage</a></td>
        <td><a href="/user/gallery/edit?id=sz0s">edit</a></td>
      </tr>
    </table>
    """

    records, candidates = parse_imx_gallery_html(html)

    assert candidates == 1
    assert records == [
        {
            "id": "sz0s",
            "name": "untitled gallery",
            "url": "https://imx.to/g/sz0s",
        }
    ]


def test_parse_imx_gallery_html_keeps_the_name_when_a_thumbnail_link_comes_first():
    html = """
    <table>
    <tr><td><a href="/g/abc1"><img src="https://imx.to/t/1.jpg"></a></td>
        <td><a href="/g/abc1">Summer Trip</a></td></tr>
    <tr><td><a href="/g/def2"><img src="https://imx.to/t/2.jpg"></a></td>
        <td><a href="/g/def2">Winter</a></td></tr>
    </table>
    """

    records, candidates = parse_imx_gallery_html(html)

    assert candidates == 4
    assert [(record["id"], record["name"]) for record in records] == [
        ("abc1", "Summer Trip"),
        ("def2", "Winter"),
    ]


def test_parse_imx_gallery_html_counts_unparseable_gallery_candidates():
    html = """
    <a href="/g/bad-id">Broken Gallery ID</a>
    <a href="/not-a-gallery/ABC123">Not a gallery</a>
    """

    records, candidates = parse_imx_gallery_html(html)

    assert records == []
    assert candidates == 1


def test_parse_vipr_gallery_html_pairs_folder_ids_with_public_urls():
    html = """
    <body>
      <a href="?op=my_files;fld_id=104485">0000010101</a>
      <a href="https://vipr.im/p/johngrimm/104485/0000010101" class="pub"></a>
      <a href="?op=fld_edit;fld_id=104485" class="edit"></a>
      <a href="?op=my_files&fld_id=0&del_folder=104485" class="delete"></a>
      <a href="?op=my_files;fld_id=37973">00Unsorted</a>
      <a href="https://vipr.im/p/johngrimm/37973/00Unsorted" class="pub"></a>
    </body>
    """

    records = parse_vipr_gallery_html(html)

    assert records == [
        {
            "id": "104485",
            "name": "0000010101",
            "url": "https://vipr.im/p/johngrimm/104485/0000010101",
            "username": "johngrimm",
        },
        {
            "id": "37973",
            "name": "00Unsorted",
            "url": "https://vipr.im/p/johngrimm/37973/00Unsorted",
            "username": "johngrimm",
        },
    ]


def test_parse_imagebam_gallery_options_uses_numeric_upload_tokens():
    html = """
    <select data-uploader-gallery-option-value-select name="gallery">
      <option value="default">Select Gallery or Create New</option>
      <option value="-1">Create New Gallery</option>
      <option value="787200">Existing Gallery</option>
      <option value="787201">Second Gallery</option>
    </select>
    """

    records = parse_imagebam_gallery_options(html)

    assert records == [
        {"id": "787200", "name": "Existing Gallery"},
        {"id": "787201", "name": "Second Gallery"},
    ]


def test_list_galleries_normalizes_sidecar_gallery_response_and_sends_credentials():
    bridge = FakeBridge(
        responses=[
            {"status": "success", "data": {"response_body": "logged in"}},
            VIPR_HOME_LOGGED_IN,
            {
                "status": "success",
                "data": {
                    "response_body": """
                    <body>
                      <a href="?op=my_files;fld_id=42">Vipr Folder</a>
                      <a href="https://vipr.im/p/user/42/Vipr%20Folder" class="pub"></a>
                    </body>
                    """,
                },
            },
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "user", "vipr_pass": "pass"})

    result = service.list_galleries("vipr.im", page=3)

    assert result.status == GalleryStatus.SUCCESS
    assert result.page == 3
    assert result.records[0] == GalleryRecord(
        service="vipr.im",
        id="42",
        name="Vipr Folder",
        url="https://vipr.im/p/user/42/Vipr%20Folder",
        raw={
            "id": "42",
            "name": "Vipr Folder",
            "url": "https://vipr.im/p/user/42/Vipr%20Folder",
            "username": "user",
        },
    )
    payload = bridge.calls[0][0]
    assert payload["action"] == "http_request"
    assert payload["generic_spec"]["form_fields"]["op"] == "login"
    assert payload["generic_spec"]["form_fields"]["login"] == "user"
    assert bridge.calls[1][0]["generic_spec"]["url"] == "https://vipr.im/"
    assert bridge.calls[1][0]["generic_spec"]["method"] == "GET"
    list_payload = bridge.calls[2][0]
    assert list_payload["generic_spec"]["url"] == "https://vipr.im/?op=my_files"
    assert "pre_request" not in list_payload["generic_spec"]


def test_list_galleries_parses_vipr_generic_html_response():
    bridge = FakeBridge(
        responses=[
            {"status": "success", "data": {"response_body": "logged in"}},
            VIPR_HOME_LOGGED_IN,
            {
                "status": "success",
                "data": {
                    "response_body": """
                    <body>
                      <a href="?op=my_files;fld_id=42">Vipr Folder</a>
                      <a href="https://vipr.im/p/user/42/Vipr%20Folder" class="pub"></a>
                    </body>
                    """,
                },
            },
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "user", "vipr_pass": "pass"})

    result = service.list_galleries("vipr.im")

    assert result.status == GalleryStatus.SUCCESS
    assert result.records[0].id == "42"
    assert result.records[0].name == "Vipr Folder"
    assert result.records[0].url == "https://vipr.im/p/user/42/Vipr%20Folder"


def test_list_galleries_parses_imagebam_upload_gallery_dropdown():
    bridge = FakeBridge(
        responses=[
            {
                "status": "success",
                "data": {"response_body": '<input type="hidden" name="_token" value="tok">'},
            },
            {
                "status": "success",
                "data": {
                    "response_body": '<form action="https://www.imagebam.com/auth/logout"></form>'
                },
            },
            {
                "status": "success",
                "data": {
                    "response_body": """
                    <body>
                      <select data-uploader-gallery-option-value-select name="gallery">
                        <option value="default">Select Gallery or Create New</option>
                        <option value="490670">DL Katia 01</option>
                      </select>
                    </body>
                    """,
                },
            },
        ]
    )
    service = GalleryService(bridge, {"imagebam_user": "user", "imagebam_pass": "pass"})

    result = service.list_galleries("imagebam.com")

    assert result.status == GalleryStatus.SUCCESS
    assert result.records[0] == GalleryRecord(
        service="imagebam.com",
        id="490670",
        name="DL Katia 01",
        raw={"id": "490670", "name": "DL Katia 01"},
    )
    login_payload = bridge.calls[1][0]
    assert login_payload["service"] == "imagebam.com"
    assert (
        login_payload["generic_spec"]["headers"]["Referer"] == "https://www.imagebam.com/auth/login"
    )
    assert login_payload["generic_spec"]["form_fields"]["email"] == "user"
    assert "pre_request" not in login_payload["generic_spec"]


def test_list_imagebam_galleries_rejects_login_page_after_post():
    bridge = FakeBridge(
        responses=[
            {
                "status": "success",
                "data": {"response_body": '<input type="hidden" name="_token" value="tok">'},
            },
            {
                "status": "success",
                "data": {"response_body": """
                    <html>
                      <body>
                        <form action="https://www.imagebam.com/auth/login">
                          <input name="email">
                        </form>
                      </body>
                    </html>
                    """},
            },
        ]
    )
    service = GalleryService(bridge, {"imagebam_user": "user", "imagebam_pass": "wrong"})

    result = service.list_galleries("imagebam.com")

    assert result.status == GalleryStatus.LOGIN_FAILED
    assert "login failed" in result.message.lower()
    assert len(bridge.calls) == 2


def test_gallery_response_parsing_reports_unreadable_and_failed_shapes():
    service = GalleryService(
        FakeBridge("not a mapping"),
        {"vipr_user": "user", "vipr_pass": "pass"},
    )

    unreadable = service.list_galleries("vipr.im")
    assert unreadable.status == GalleryStatus.LOGIN_FAILED
    assert "login failed" in unreadable.message.lower()

    service.bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            {"status": "success", "data": {"id": "42"}},
        ]
    )
    wrong_shape = service.list_galleries("vipr.im")
    assert wrong_shape.status == GalleryStatus.EMPTY

    # A login the host answered with 200 but did not accept is a login failure.
    service.bridge = FakeBridge({"status": "success", "data": {"id": "42"}})
    not_logged_in = service.list_galleries("vipr.im")
    assert not_logged_in.status == GalleryStatus.LOGIN_FAILED

    service.bridge = FakeBridge({"type": "error", "msg": "auth expired"})
    failed = service.list_galleries("vipr.im")
    assert failed.status == GalleryStatus.LOGIN_FAILED
    assert "login failed" in failed.message.lower()


def test_list_galleries_reports_unsupported_service_without_sidecar_call():
    bridge = FakeBridge()
    service = GalleryService(bridge, {})

    result = service.list_galleries("unknown.host")

    assert result.status == GalleryStatus.UNSUPPORTED
    assert bridge.calls == []


def test_list_galleries_reports_unsupported_operation_for_pixhost_listing():
    bridge = FakeBridge()
    service = GalleryService(bridge, {})

    result = service.list_galleries("pixhost.cc")

    assert result.status == GalleryStatus.UNSUPPORTED
    assert "listing is not supported" in result.message
    assert bridge.calls == []


def test_list_galleries_distinguishes_empty_from_parse_failure():
    empty = GalleryService(
        FakeBridge(
            responses=[
                VIPR_LOGIN_POSTED,
                VIPR_HOME_LOGGED_IN,
                {"type": "data", "status": "success", "data": []},
            ]
        ),
        {"vipr_user": "user", "vipr_pass": "pass"},
    )
    parse_failed = GalleryService(
        FakeBridge(
            responses=[
                VIPR_LOGIN_POSTED,
                VIPR_HOME_LOGGED_IN,
                {"type": "data", "status": "success", "data": [{"name": "No ID"}]},
            ]
        ),
        {"vipr_user": "user", "vipr_pass": "pass"},
    )

    assert empty.list_galleries("vipr.im").status == GalleryStatus.EMPTY
    assert parse_failed.list_galleries("vipr.im").status == GalleryStatus.EMPTY


def test_list_galleries_requires_imx_credentials_without_vipr_fallback():
    bridge = FakeBridge()
    service = GalleryService(
        bridge,
        {
            "vipr_user": "wrong-service-user",
            "vipr_pass": "wrong-service-pass",
        },
    )

    result = service.list_galleries("imx.to")

    assert result.status == GalleryStatus.MISSING_CREDENTIALS
    assert "IMX API key" in result.message
    assert bridge.calls == []


def test_gallery_credential_validation_is_service_specific():
    bridge = FakeBridge()
    service = GalleryService(bridge, {"vipr_user": "user"})

    vipr_result = service.list_galleries("vipr.im")
    assert vipr_result.status == GalleryStatus.MISSING_CREDENTIALS
    assert "Vipr password" in vipr_result.message

    create_result = service.create_gallery("vipr.im", "Folder")
    assert create_result.status == GalleryStatus.MISSING_CREDENTIALS
    assert bridge.calls == []

    service = GalleryService(bridge, {})
    assert "IMX API key" in service._missing_credentials("imx.to")
    service.set_imx_php_session("manual-session")
    assert service._missing_credentials("imx.to") == "IMX API key"
    service.creds["imx_api"] = "key"
    assert service._missing_credentials("imx.to") == ""

    service = GalleryService(bridge, {"imagebam_user": "user"})
    result = service.list_galleries("imagebam.com")
    assert result.status == GalleryStatus.MISSING_CREDENTIALS
    assert "ImageBam password" in result.message


def test_create_gallery_normalizes_pixhost_success_response():
    bridge = FakeBridge(
        {
            "status": "success",
            "data": {
                "gallery_name": "Created Gallery",
                "gallery_hash": "abc123",
                "gallery_upload_hash": "upload456",
                "gallery_url": "https://pixhost.cc/gallery/abc123",
            },
        }
    )
    service = GalleryService(bridge, {})

    result = service.create_gallery("pixhost.cc", "Created Gallery")

    assert result.status == GalleryStatus.SUCCESS
    assert result.record.id == "abc123"
    assert result.record.upload_hash == "upload456"
    payload = bridge.calls[0][0]
    assert payload["action"] == "http_request"
    assert payload["generic_spec"]["form_fields"] == {"gallery_name": "Created Gallery"}


def test_create_imx_gallery_uses_live_login_and_add_gallery_forms(monkeypatch):
    fake_session = FakeImxSession()
    monkeypatch.setattr("modules.gallery_service.requests.Session", lambda: fake_session)
    service = GalleryService(
        FakeBridge(), {"imx_user": "user", "imx_pass": "secret", "imx_api": "key"}
    )

    result = service.create_gallery("imx.to", "Batch Gallery")

    assert result.status == GalleryStatus.SUCCESS
    assert result.record == GalleryRecord(
        service="imx.to",
        id="abc123",
        name="Batch Gallery",
        url="https://imx.to/g/abc123",
        raw={"id": "abc123", "name": "Batch Gallery"},
    )
    assert fake_session.get_calls[0][0] == "https://imx.to/login.php"
    assert fake_session.post_calls[0] == (
        "https://imx.to/login.php",
        {
            "usr_email": "user",
            "pwd": "secret",
            "doLogin": "Login",
        },
        10,
    )
    assert fake_session.post_calls[1] == (
        "https://imx.to/user/gallery/add",
        {"gallery_name": "Batch Gallery", "submit_new_gallery": "Add"},
        15,
    )


def test_sync_all_imx_galleries_uses_one_login_and_stops_at_empty_page(monkeypatch):
    fake_session = FakePagedImxSession(
        {
            "1": "\n".join(
                f'<a href="/g/page1{index:03d}">Page One {index:03d}</a>' for index in range(100)
            ),
            "2": """
            <a href="/g/page2a">Page Two A</a>
            """,
            "3": "",
        }
    )
    progress = []
    monkeypatch.setattr("modules.gallery_service.requests.Session", lambda: fake_session)
    service = GalleryService(
        FakeBridge(), {"imx_user": "user", "imx_pass": "secret", "imx_api": "key"}
    )

    result = service.sync_all_galleries(
        "imx.to", progress_callback=lambda page, total: progress.append((page, total))
    )

    assert result.status == GalleryStatus.SUCCESS
    assert result.page == 2
    assert len(result.records) == 101
    assert result.records[0].id == "page1000"
    assert result.records[-1].id == "page2a"
    assert progress == [(1, 100), (2, 101)]
    assert fake_session.post_calls == [
        (
            "https://imx.to/login.php",
            {
                "usr_email": "user",
                "pwd": "secret",
                "doLogin": "Login",
            },
            10,
        )
    ]
    assert [call[0] for call in fake_session.get_calls] == [
        "https://imx.to/login.php",
        "https://imx.to/user/dashboard",
        "https://imx.to/user/galleries?page=1&limit=200",
        "https://imx.to/user/galleries?page=2&limit=200",
    ]


def test_delete_imx_gallery_posts_edit_form_and_confirms_gallery_removed(monkeypatch):
    fake_session = FakeImxSession()
    monkeypatch.setattr("modules.gallery_service.requests.Session", lambda: fake_session)
    service = GalleryService(
        FakeBridge(), {"imx_user": "user", "imx_pass": "secret", "imx_api": "key"}
    )
    record = GalleryRecord(service="imx.to", id="abc123", name="Delete Me")

    result = service.delete_gallery("imx.to", record)

    assert result.status == GalleryStatus.SUCCESS
    assert result.record.id == "abc123"
    assert result.message == "Deleted gallery 'Delete Me' (abc123)."
    assert fake_session.get_calls[0][0] == "https://imx.to/login.php"
    assert fake_session.post_calls[0] == (
        "https://imx.to/login.php",
        {
            "usr_email": "user",
            "pwd": "secret",
            "doLogin": "Login",
        },
        10,
    )
    assert fake_session.post_calls[1] == (
        "https://imx.to/user/gallery/edit?id=abc123",
        {"delete_confirm": "on", "delete_gallery": "Remove Gallery"},
        15,
    )
    assert fake_session.get_calls[2] == (
        "https://imx.to/user/galleries?page=1&limit=200",
        10,
    )


def test_delete_imx_gallery_reports_error_when_gallery_still_listed(monkeypatch):
    class FakeStillListedSession(FakeImxSession):
        def get(self, url, timeout=0):
            self.get_calls.append((url, timeout))
            if url == "https://imx.to/user/galleries?page=1&limit=200":
                return FakeResponse(
                    '<a href="/g/abc123">Delete Me</a>',
                    url=url,
                )
            return FakeResponse(
                '<a href="/logout.php">Log out</a>' if url.endswith("/dashboard") else "", url=url
            )

    fake_session = FakeStillListedSession()
    monkeypatch.setattr("modules.gallery_service.requests.Session", lambda: fake_session)
    service = GalleryService(
        FakeBridge(), {"imx_user": "user", "imx_pass": "secret", "imx_api": "key"}
    )

    result = service.delete_gallery("imx.to", "abc123")

    assert result.status == GalleryStatus.ERROR
    assert "still lists gallery" in result.message


def test_create_gallery_maps_login_failures_to_login_failed_status():
    bridge = FakeBridge({"status": "failed", "msg": "login failed"})
    service = GalleryService(bridge, {"vipr_user": "user", "vipr_pass": "pass"})

    result = service.create_gallery("vipr.im", "Private Folder")

    assert result.status == GalleryStatus.LOGIN_FAILED


def test_create_vipr_gallery_posts_file_manager_form_and_parses_created_folder():
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            _vipr_folders(),
            {
                "status": "success",
                "data": {
                    "response_body": """
                    <body>
                      <a href="?op=my_files;fld_id=104999">New Folder</a>
                      <a href="https://vipr.im/p/johngrimm/104999/New%20Folder" class="pub"></a>
                    </body>
                    """,
                },
            },
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "user", "vipr_pass": "pass"})

    result = service.create_gallery("vipr.im", "New Folder")

    assert result.status == GalleryStatus.SUCCESS
    assert result.record == GalleryRecord(
        service="vipr.im",
        id="104999",
        name="New Folder",
        url="https://vipr.im/p/johngrimm/104999/New%20Folder",
        raw={
            "id": "104999",
            "name": "New Folder",
            "url": "https://vipr.im/p/johngrimm/104999/New%20Folder",
            "username": "johngrimm",
        },
    )
    login_payload = bridge.calls[0][0]
    assert login_payload["generic_spec"]["form_fields"]["op"] == "login"
    assert login_payload["generic_spec"]["form_fields"]["login"] == "user"
    assert bridge.calls[2][0]["generic_spec"]["url"] == "https://vipr.im/?op=my_files"
    payload = bridge.calls[3][0]
    spec = payload["generic_spec"]
    assert spec["url"] == "https://vipr.im/"
    assert spec["method"] == "POST"
    assert spec["form_fields"]["op"] == "my_files"
    assert spec["form_fields"]["create_new_folder"] == "New Folder"
    assert "pre_request" not in spec
    assert "extract_fields" not in spec


def test_delete_vipr_gallery_calls_delete_endpoint_and_confirms_folder_removed():
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            {
                "status": "success",
                "data": {
                    "response_body": """
                    <body>
                      <a href="?op=my_files;fld_id=104998">Other Folder</a>
                      <a href="https://vipr.im/p/johngrimm/104998/Other%20Folder" class="pub"></a>
                    </body>
                    """,
                },
            },
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "user", "vipr_pass": "pass"})
    record = GalleryRecord(service="vipr.im", id="104999", name="Delete Me")

    result = service.delete_gallery("vipr.im", record)

    assert result.status == GalleryStatus.SUCCESS
    assert result.record.id == "104999"
    assert result.message == "Deleted gallery 'Delete Me' (104999)."
    login_payload = bridge.calls[0][0]
    assert login_payload["generic_spec"]["form_fields"]["op"] == "login"
    assert login_payload["generic_spec"]["form_fields"]["login"] == "user"
    payload = bridge.calls[2][0]
    spec = payload["generic_spec"]
    assert payload["service"] == "vipr.im"
    assert spec["method"] == "GET"
    assert spec["url"] == "https://vipr.im/?op=my_files&fld_id=0&del_folder=104999"
    assert "pre_request" not in spec
    assert "extract_fields" not in spec


def test_delete_vipr_gallery_reports_error_when_folder_still_listed():
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            {
                "status": "success",
                "data": {
                    "response_body": """
                    <body>
                      <a href="?op=my_files;fld_id=104999">Delete Me</a>
                      <a href="https://vipr.im/p/johngrimm/104999/Delete%20Me" class="pub"></a>
                    </body>
                    """,
                },
            },
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "user", "vipr_pass": "pass"})

    result = service.delete_gallery("vipr.im", "104999")

    assert result.status == GalleryStatus.ERROR
    assert "still lists gallery" in result.message


def test_delete_gallery_rejects_unsupported_service_without_sidecar_call():
    bridge = FakeBridge()
    service = GalleryService(bridge, {})

    result = service.delete_gallery("pixhost.cc", "abc123")

    assert result.status == GalleryStatus.UNSUPPORTED
    assert bridge.calls == []


def test_other_host_writes_preserve_the_retired_gallery_archive(tmp_path):
    path = tmp_path / "gallery_cache.json"
    old = {
        "0007": {
            "name": "Album",
            "url": "https://www.turboimagehost.com/album/0007/a",
            "pinned": True,
            "notes": ["original", "café"],
        },
        "incomplete": None,
    }
    path.write_text(json.dumps({"services": {"turboimagehost": old}}), encoding="utf-8")
    cache = GalleryCache(str(path))
    item = GalleryRecord("vipr.im", "12", "New")
    cache.upsert_record(item)
    cache.toggle_pinned(item)
    cache.remove_record(item.service, item.id)
    assert json.loads(path.read_text(encoding="utf-8"))["services"]["turboimagehost"] == old
    (album,) = cache.records_for_service("turboimagehost")
    assert album.id == "0007" and album.raw["pinned"] and album.url == old["0007"]["url"]


def test_gallery_cache_persists_records_pins_and_last_used(tmp_path):
    cache = GalleryCache(str(tmp_path / "gallery_cache.json"))
    record = GalleryRecord(
        service="imx.to",
        id="abc123",
        name="Original Gallery",
        url="https://imx.to/g/abc123",
        raw={"extra": "kept"},
    )

    cache.upsert_record(record)
    loaded = cache.records_for_service("imx.to")[0]

    assert loaded.name == "Original Gallery"
    assert loaded.raw["_cached"] is True
    assert loaded.raw["extra"] == "kept"

    assert cache.toggle_pinned(loaded) is True
    cache.mark_used(loaded, "2026-06-21T10:00:00+00:00")
    cache.upsert_record(
        GalleryRecord(
            service="imx.to",
            id="abc123",
            name="Renamed Gallery",
            url="https://imx.to/g/abc123",
        )
    )

    reloaded = cache.records_for_service("imx.to")[0]
    assert reloaded.name == "Renamed Gallery"
    assert reloaded.raw["pinned"] is True
    assert reloaded.raw["last_used_at"] == "2026-06-21T10:00:00+00:00"
    assert not (tmp_path / "gallery_cache.json.tmp").exists()


def test_gallery_cache_remove_record_deletes_only_requested_gallery(tmp_path):
    cache = GalleryCache(str(tmp_path / "gallery_cache.json"))
    keep = GalleryRecord(service="vipr.im", id="42", name="Keep")
    remove = GalleryRecord(service="vipr.im", id="43", name="Remove")
    cache.upsert_records("vipr.im", [keep, remove])

    assert cache.remove_record("vipr.im", "43") is True
    assert cache.remove_record("vipr.im", "missing") is False

    remaining = cache.records_for_service("vipr.im")
    assert [record.id for record in remaining] == ["42"]


def test_gallery_cache_keeps_large_imx_sync_until_user_deletes(tmp_path):
    cache = GalleryCache(str(tmp_path / "gallery_cache.json"))
    records = [
        GalleryRecord(
            service="imx.to",
            id=f"id{index:04d}",
            name=f"Gallery {index:04d}",
            url=f"https://imx.to/g/id{index:04d}",
        )
        for index in range(650)
    ]

    cache.upsert_records("imx.to", records)

    loaded = cache.records_for_service("imx.to")
    assert len(loaded) == 650
    assert {record.id for record in loaded} == {record.id for record in records}


def test_gallery_cache_backs_up_corrupt_json(tmp_path):
    cache_path = tmp_path / "gallery_cache.json"
    cache_path.write_text("{not json", encoding="utf-8")
    cache = GalleryCache(str(cache_path))

    assert cache.load() == {"version": 1, "services": {}}
    backups = list(tmp_path.glob("gallery_cache.json.corrupt-*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{not json"


def test_gallery_cache_merges_legacy_pixhost_service_bucket(tmp_path):
    cache_path = tmp_path / "gallery_cache.json"
    cache_path.write_text(
        """
{
  "version": 1,
  "services": {
    "pixhost.to": {
      "abc123": {
        "id": "abc123",
        "name": "Legacy Gallery",
        "url": "https://pixhost.to/gallery/abc123",
        "raw": {},
        "pinned": true
      }
    }
  }
}
""".strip(),
        encoding="utf-8",
    )
    cache = GalleryCache(str(cache_path))

    records = cache.records_for_service("pixhost.cc")

    assert len(records) == 1
    assert records[0].service == "pixhost.cc"
    assert records[0].url == "https://pixhost.cc/gallery/abc123"
    assert records[0].raw["pinned"] is True
    assert cache.records_for_service("pixhost.to")[0].id == "abc123"


def test_gallery_cache_concurrent_upserts_keep_all_records(tmp_path):
    import threading

    cache = GalleryCache(str(tmp_path / "gallery_cache.json"))
    records = [
        GalleryRecord(service="imx.to", id=f"g{index}", name=f"Gallery {index}", url="", raw={})
        for index in range(50)
    ]

    threads = [threading.Thread(target=cache.upsert_record, args=(record,)) for record in records]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)

    assert len(cache.records_for_service("imx.to")) == 50
    assert not list(tmp_path.glob("*.tmp"))


class ClosingImxSession(FakeImxSession):
    def __init__(self):
        super().__init__()
        self.closed = False

    def close(self):
        self.closed = True


def test_imx_list_closes_session_on_success(monkeypatch):
    fake_session = ClosingImxSession()
    monkeypatch.setattr("modules.gallery_service.requests.Session", lambda: fake_session)
    service = GalleryService(
        FakeBridge(), {"imx_user": "user", "imx_pass": "secret", "imx_api": "key"}
    )

    service._list_imx_galleries(1)

    assert fake_session.closed is True


def test_imx_create_closes_session_on_success(monkeypatch):
    fake_session = ClosingImxSession()
    monkeypatch.setattr("modules.gallery_service.requests.Session", lambda: fake_session)
    service = GalleryService(
        FakeBridge(), {"imx_user": "user", "imx_pass": "secret", "imx_api": "key"}
    )

    result = service._create_imx_gallery("Batch Gallery")

    assert result.status == GalleryStatus.SUCCESS
    assert fake_session.closed is True


# --- Vipr login verification and folder creation -----------------------------


def _vipr_body(html):
    return {"status": "success", "data": {"response_body": html}}


def _vipr_folders(*folders):
    rows = "".join(f'<a href="?op=my_files;fld_id={fid}">{name}</a>' for fid, name in folders)
    return _vipr_body(f"<body>{rows}</body>")


VIPR_LOGIN_POSTED = _vipr_body("<html>ok</html>")
# Vipr fills the upload form's sess_id only for a logged-in account; the
# upload pre_request relies on the same field.
VIPR_HOME_LOGGED_IN = _vipr_body('<form><input type="hidden" name="sess_id" value="SESS1"></form>')
VIPR_HOME_LOGGED_OUT = _vipr_body(
    '<form><input type="hidden" name="sess_id" value="">'
    '<input name="op" value="login"><input name="password"></form>'
)


def test_vipr_list_reports_login_failure_when_the_session_is_not_logged_in():
    bridge = FakeBridge(responses=[_vipr_body("Incorrect Login or Password"), VIPR_HOME_LOGGED_OUT])
    service = GalleryService(bridge, {"vipr_user": "alice", "vipr_pass": "wrong"})

    result = service.list_galleries("vipr.im")

    assert result.status == GalleryStatus.LOGIN_FAILED
    assert "login failed" in result.message.lower()
    assert [call[0]["generic_spec"]["url"] for call in bridge.calls] == [
        "https://vipr.im/",
        "https://vipr.im/",
    ]


def test_vipr_create_reports_login_failure_for_a_wrong_password():
    bridge = FakeBridge(responses=[_vipr_body("Incorrect Login or Password"), VIPR_HOME_LOGGED_OUT])
    service = GalleryService(bridge, {"vipr_user": "alice", "vipr_pass": "wrong"})

    result = service.create_gallery("vipr.im", "New Set")

    assert result.status == GalleryStatus.LOGIN_FAILED
    assert not any(
        "create_new_folder" in (call[0]["generic_spec"].get("form_fields") or {})
        for call in bridge.calls
    )


def test_vipr_create_returns_the_new_folder_when_the_name_is_already_used():
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            _vipr_folders(("101", "Summer")),
            _vipr_folders(("101", "Summer"), ("201", "Summer")),
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "alice", "vipr_pass": "right"})

    result = service.create_gallery("vipr.im", "Summer")

    assert result.status == GalleryStatus.SUCCESS
    assert result.record.id == "201"
    create_spec = bridge.calls[3][0]["generic_spec"]
    assert create_spec["form_fields"]["create_new_folder"] == "Summer"


def test_vipr_create_lists_folders_again_when_the_create_page_has_no_list():
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            _vipr_folders(("101", "Summer")),
            _vipr_body("<html>Folder created</html>"),
            _vipr_folders(("101", "Summer"), ("202", "Winter")),
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "alice", "vipr_pass": "right"})

    result = service.create_gallery("vipr.im", "Winter")

    assert result.status == GalleryStatus.SUCCESS
    assert result.record.id == "202"
    assert bridge.calls[4][0]["generic_spec"]["url"] == "https://vipr.im/?op=my_files"


def test_vipr_create_never_reports_an_existing_folder_as_created():
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            _vipr_folders(("101", "Summer")),
            _vipr_folders(("101", "Summer")),
            _vipr_folders(("101", "Summer")),
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "alice", "vipr_pass": "right"})

    result = service.create_gallery("vipr.im", "Summer")

    assert result.status == GalleryStatus.PARSE_FAILED
    assert result.record is None


def test_vipr_create_prefers_a_folder_id_named_by_the_create_response():
    created = _vipr_folders(("101", "Summer"), ("201", "Summer"), ("305", "Summer"))
    created["data"]["final_url"] = "https://vipr.im/?op=my_files&fld_id=305"
    bridge = FakeBridge(
        responses=[
            VIPR_LOGIN_POSTED,
            VIPR_HOME_LOGGED_IN,
            _vipr_folders(("101", "Summer")),
            created,
        ]
    )
    service = GalleryService(bridge, {"vipr_user": "alice", "vipr_pass": "right"})

    result = service.create_gallery("vipr.im", "Summer")

    assert result.status == GalleryStatus.SUCCESS
    assert result.record.id == "305"
