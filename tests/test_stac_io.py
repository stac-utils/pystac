import json
import logging
import os
import tempfile
import unittest
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest
from pytest import MonkeyPatch

import pystac
from pystac import Catalog, Item, ItemCollection, STACObject
from pystac.stac_io import DefaultStacIO, DuplicateKeyReportingMixin, StacIO
from pystac.version import get_stac_version
from tests.utils import TestCases


def test_read_write_collection() -> None:
    collection = pystac.read_file(
        TestCases.get_path("data-files/collections/multi-extent.json")
    )
    with tempfile.TemporaryDirectory() as tmp_dir:
        dest_href = os.path.join(tmp_dir, "collection.json")
        pystac.write_file(collection, dest_href=dest_href)
        assert os.path.exists(dest_href), "File was not written."


def test_read_write_collection_with_file_protocol() -> None:
    collection = pystac.read_file(
        "file://" + TestCases.get_path("data-files/collections/multi-extent.json")
    )
    with tempfile.TemporaryDirectory() as tmp_dir:
        dest_href = os.path.join(tmp_dir, "collection.json")
        pystac.write_file(collection, dest_href="file://" + dest_href)
        assert os.path.exists(dest_href), "File was not written."


def test_read_item() -> None:
    item = pystac.read_file(TestCases.get_path("data-files/item/sample-item.json"))
    with tempfile.TemporaryDirectory() as tmp_dir:
        dest_href = os.path.join(tmp_dir, "item.json")
        pystac.write_file(item, dest_href=dest_href)
        assert os.path.exists(dest_href), "File was not written."


def test_read_write_catalog() -> None:
    catalog = pystac.read_file(
        TestCases.get_path("data-files/catalogs/test-case-1/catalog.json")
    )
    with tempfile.TemporaryDirectory() as tmp_dir:
        dest_href = os.path.join(tmp_dir, "catalog.json")
        pystac.write_file(catalog, dest_href=dest_href)
        assert os.path.exists(dest_href), "File was not written."


def test_read_item_collection_raises_exception() -> None:
    with pytest.raises(pystac.STACTypeError):
        _ = pystac.read_file(
            TestCases.get_path("data-files/item-collection/sample-item-collection.json")
        )


def test_read_item_dict() -> None:
    stac_io = StacIO.default()
    item_dict = stac_io.read_json(
        TestCases.get_path("data-files/item/sample-item.json")
    )
    item = pystac.read_dict(item_dict)
    assert isinstance(item, pystac.Item)


def test_read_collection_dict() -> None:
    stac_io = StacIO.default()
    collection_dict = stac_io.read_json(
        TestCases.get_path("data-files/collections/multi-extent.json")
    )
    collection = pystac.read_dict(collection_dict)
    assert isinstance(collection, pystac.Collection)


def test_read_catalog_dict() -> None:
    stac_io = StacIO.default()
    catalog_dict = stac_io.read_json(
        TestCases.get_path("data-files/catalogs/test-case-1/catalog.json")
    )
    catalog = pystac.read_dict(catalog_dict)
    assert isinstance(catalog, pystac.Catalog)


def test_read_from_stac_object() -> None:
    catalog = pystac.STACObject.from_file(
        TestCases.get_path("data-files/catalogs/test-case-1/catalog.json")
    )
    assert isinstance(catalog, pystac.Catalog)


def test_report_duplicate_keys() -> None:
    # Directly from dict
    class ReportingStacIO(DefaultStacIO, DuplicateKeyReportingMixin):
        pass

    stac_io = ReportingStacIO()
    test_json = """{
        "key": "value_1",
        "key": "value_2"
    }"""

    with pytest.raises(pystac.DuplicateObjectKeyError) as excinfo:
        stac_io.json_loads(test_json)
    assert str(excinfo.value) == 'Found duplicate object name "key"'

    # From file
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_href = os.path.join(tmp_dir, "test.json")
        with open(src_href, "w") as dst:
            dst.write(test_json)

        with pytest.raises(pystac.DuplicateObjectKeyError) as excinfo:
            stac_io.read_json(src_href)
        assert str(excinfo.value), f'Found duplicate object name "key" in {src_href}'


@unittest.mock.patch("pystac.stac_io.urllib3.PoolManager.request")
def test_headers_stac_io(request_mock: unittest.mock.MagicMock) -> None:
    stac_io = DefaultStacIO(headers={"Authorization": "api-key fake-api-key-value"})

    catalog = pystac.Catalog("an-id", "a description").to_dict()
    # required until https://github.com/stac-utils/pystac/pull/896 is merged
    catalog["links"] = []
    request_mock.return_value.__enter__.return_value.status = 200
    request_mock.return_value.__enter__.return_value.read.return_value = json.dumps(
        catalog
    ).encode("utf-8")
    pystac.Catalog.from_file("https://example.com/catalog.json", stac_io=stac_io)

    headers = request_mock.call_args[1]["headers"]
    assert headers == {"User-Agent": f"pystac/{pystac.__version__}", **stac_io.headers}


@pytest.mark.parametrize("use_urllib3", [True, False])
@pytest.mark.parametrize("status_code", [200, 403])
def test_default_stac_io_debug_logging_omits_headers(
    use_urllib3: bool,
    status_code: int,
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Credentials reach outgoing requests, but are omitted from debug logs."""
    url = "https://example.test/catalog.json"
    headers = {
        "Authorization": "Bearer super-secret-token",
        "X-API-Key": "secret-api-key",
        "Cookie": "session=secret-cookie",
    }
    captured_headers: dict[str, str] = {}

    if use_urllib3:
        urllib3 = pytest.importorskip("urllib3")

        class FakeUrllib3Response:
            status = status_code
            reason = "Forbidden"
            headers: dict[str, str] = {}

            def read(self) -> bytes:
                return b"{}"

            def __enter__(self) -> "FakeUrllib3Response":
                return self

            def __exit__(self, *args: object) -> None:
                pass

        class FakePoolManager:
            def request(
                self,
                method: str,
                target_url: str,
                headers: dict[str, str] | None = None,
                **kwargs: object,
            ) -> FakeUrllib3Response:
                assert method == "GET"
                assert target_url == url
                if headers is not None:
                    captured_headers.update(headers)
                return FakeUrllib3Response()

        monkeypatch.setattr(pystac.stac_io, "HAS_URLLIB3", True)
        monkeypatch.setattr(urllib3, "PoolManager", FakePoolManager)
    else:

        class FakeUrllibResponse:
            def read(self) -> bytes:
                return b"{}"

            def __enter__(self) -> "FakeUrllibResponse":
                return self

            def __exit__(self, *args: object) -> None:
                pass

        def fake_urlopen(req: Any) -> FakeUrllibResponse:
            assert req.full_url == url
            captured_headers.update(dict(req.header_items()))
            if status_code >= 400:
                raise HTTPError(url, status_code, "Forbidden", req.headers, None)
            return FakeUrllibResponse()

        monkeypatch.setattr(pystac.stac_io, "HAS_URLLIB3", False)
        monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    stac_io = DefaultStacIO(headers=headers)
    with caplog.at_level(logging.DEBUG, logger="pystac.stac_io"):
        if status_code == 200:
            assert stac_io.read_text(url) == "{}"
        else:
            with pytest.raises(Exception, match=f"Could not read uri {url}"):
                stac_io.read_text(url)

    normalized = {k.lower(): v for k, v in captured_headers.items()}
    for name, value in headers.items():
        assert normalized[name.lower()] == value
        assert value not in caplog.text
    assert f"GET {url}" in caplog.text
    assert "Headers:" not in caplog.text


@pytest.mark.vcr()
def test_retry_stac_io() -> None:
    # This doesn't test any retry behavior, but it does make sure that we can
    # still read objects.
    _ = pytest.importorskip("urllib3")
    from pystac.stac_io import RetryStacIO

    stac_io = RetryStacIO()
    _ = stac_io.read_stac_object("https://planetarycomputer.microsoft.com/api/stac/v1")


@pytest.mark.vcr()
def test_retry_stac_io_404() -> None:
    # This doesn't test any retry behavior, but it does make sure that we can
    # error when an object doesn't exist.
    _ = pytest.importorskip("urllib3")
    from pystac.stac_io import RetryStacIO

    stac_io = RetryStacIO()
    with pytest.raises(Exception):
        _ = stac_io.read_stac_object(
            "https://planetarycomputer.microsoft.com"
            "/api/stac/v1/collections/not-a-collection-id"
        )


def test_read_text_raises_on_429_with_urllib3(
    monkeypatch: MonkeyPatch,
) -> None:
    # https://github.com/stac-utils/pystac/issues/1738
    urllib3 = pytest.importorskip("urllib3")

    class FakeResponse:
        status = 429

        def read(self) -> bytes:
            return b'{"error": "Nope!"}'

        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *args: object) -> None:
            pass

    class FakePoolManager:
        def request(self, *args: object, **kwargs: object) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(urllib3, "PoolManager", FakePoolManager)

    stac_io = DefaultStacIO()
    with pytest.raises(Exception):
        stac_io.read_text("http://localhost:5000")


def test_retry_stac_io_raises_on_429(monkeypatch: MonkeyPatch) -> None:
    # https://github.com/stac-utils/pystac/issues/1738
    pytest.importorskip("urllib3")
    from urllib3 import PoolManager

    from pystac.stac_io import RetryStacIO

    class FakeResponse:
        status = 429
        reason = "Too Many Requests"
        headers: dict[str, str] = {}
        data = b'{"error": "Nope!"}'

    def fake_request(
        self: PoolManager, *args: object, **kwargs: object
    ) -> FakeResponse:
        return FakeResponse()

    monkeypatch.setattr(PoolManager, "request", fake_request)

    stac_io = RetryStacIO()
    with pytest.raises(Exception):
        stac_io.read_text("http://localhost:5000")


def test_save_http_href_errors(tmp_path: Path) -> None:
    catalog = pystac.Catalog(id="test-catalog", description="")
    catalog.set_self_href("http://pystac.test/catalog.json")
    with pytest.raises(NotImplementedError):
        catalog.save_object()


@pytest.mark.vcr()
def test_urls_with_non_ascii_characters() -> None:
    from pystac.stac_io import HAS_URLLIB3

    url = "https://capella-open-data.s3.us-west-2.amazonaws.com/stac/capella-open-data-by-capital/capella-open-data-malé/collection.json"

    if HAS_URLLIB3:
        pystac.Collection.from_file(url)
    else:
        with pytest.raises(pystac.STACError):
            pystac.Collection.from_file(url)


@pytest.mark.vcr()
def test_proj_json_schema_is_readable() -> None:
    from pystac.stac_io import DefaultStacIO

    stac_io = DefaultStacIO()
    _ = stac_io.read_text_from_href(
        "https://proj.org/schemas/v0.7/projjson.schema.json"
    )


@pytest.mark.vcr()
def test_custom_stac_io() -> None:
    class CustomStacIO(DefaultStacIO):
        def __init__(self, headers: dict[str, str] | None = None):
            super().__init__(headers)
            self.calls = 0

        def read_text_from_href(self, href: str) -> str:
            self.calls += 1
            return super().read_text_from_href(href)

    stac_io = CustomStacIO()
    item = pystac.read_file(
        "https://raw.githubusercontent.com/radiantearth/stac-spec/refs/heads/master/examples/simple-item.json",
        stac_io=stac_io,
    )
    link = item.get_single_link(rel="self")
    assert link
    link.get_href()
    assert stac_io.calls == 2


### Tests for opting out of migration with the ``migrate`` kwarg or ``StacIO.migrate

CATALOG = TestCases.get_path("data-files/examples/1.0.0/catalog.json")
ITEM = TestCases.get_path("data-files/examples/1.0.0/collectionless-item.json")
ITEM_COLLECTION = TestCases.get_path(
    "data-files/item-collection/item-collection-1.0.0.json"
)


def assert_migrated(obj: STACObject | ItemCollection, expected: bool) -> None:
    """Checks the item, or for catalogs, the item resolved through the catalog."""
    if isinstance(obj, Catalog):
        items = list(obj.get_items())
    elif isinstance(obj, ItemCollection):
        items = list(obj)
    else:
        assert isinstance(obj, Item)
        items = [obj]
    assert len(items) == 1
    assert items[0].properties["license"] == ("other" if expected else "various")

    stac_version = items[0].to_dict(transform_hrefs=False)["stac_version"]
    assert stac_version == get_stac_version() if expected else "1.0.0"


Reader = Callable[..., STACObject | ItemCollection]


def read_item_dict(**kwargs: Any) -> STACObject:
    with open(ITEM) as f:
        return pystac.read_dict(json.load(f), **kwargs)


READERS: dict[str, Reader] = {
    "read_file": partial(pystac.read_file, CATALOG),
    "read_dict": read_item_dict,
    "STACObject.from_file": partial(STACObject.from_file, CATALOG),
    "Catalog.from_file": partial(Catalog.from_file, CATALOG),
    "Item.from_file": partial(Item.from_file, ITEM),
    "ItemCollection.from_file": partial(ItemCollection.from_file, ITEM_COLLECTION),
}


@pytest.fixture(params=READERS)
def read(request: pytest.FixtureRequest) -> Reader:
    return READERS[request.param]


def test_stac_io_migrate_attr() -> None:
    assert StacIO.default().migrate is True
    assert DefaultStacIO(migrate=False).migrate is False


def test_migrates_by_default(read: Reader) -> None:
    assert_migrated(read(), True)


def test_migrate_kwarg(read: Reader) -> None:
    assert_migrated(read(migrate=False), False)
    assert_migrated(read(migrate=True), True)


def test_stac_io_migrate(read: Reader) -> None:
    assert_migrated(read(stac_io=DefaultStacIO(migrate=False)), False)


def test_stac_io_and_migrate_kwarg_raises(read: Reader) -> None:
    with pytest.raises(ValueError, match="stac_io"):
        read(stac_io=DefaultStacIO(), migrate=False)


def test_migrate_kwarg_does_not_change_default_stac_io() -> None:
    pystac.read_file(CATALOG, migrate=False)
    assert StacIO.default().migrate is True
    assert_migrated(pystac.read_file(CATALOG), True)
