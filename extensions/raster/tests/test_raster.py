import json
from pathlib import Path
from typing import Any

import pytest
from pytest_pystac.plugin import assert_to_from_dict

import pystac
from pystac import ExtensionTypeError, Item
from pystac.extensions.raster import (
    DataType,
    Histogram,
    NoDataStrings,
    RasterBand,
    RasterExtension,
    Sampling,
    Statistics,
)
from pystac.utils import get_opt

DATA_FILES = Path(__file__).resolve().parent / "data-files"

PLANET_EXAMPLE_URI = str(DATA_FILES / "raster-planet-example.json")


@pytest.fixture
def ext_item() -> pystac.Item:
    with pytest.warns(UserWarning, match="Dropping name of raster:bands"):
        return pystac.Item.from_file(PLANET_EXAMPLE_URI)


def test_band_names_different_from_eo_give_way(ext_item: pystac.Item) -> None:
    bands = get_opt(ext_item.assets["data"].bands)
    assert [band.name for band in bands] == ["band-1", "band-2", "band-3", "band-4"]
    assert bands[0].extra_fields["raster:scale"] == 0.01
    assert bands[0].extra_fields["eo:common_name"] == "red"
    assert "raster:bands" not in ext_item.assets["data"].extra_fields
    assert "eo:bands" not in ext_item.assets["data"].extra_fields
    assert RasterExtension.get_schema_uri() in ext_item.stac_extensions


SENTINEL2_EXAMPLE_URI = str(DATA_FILES / "raster-sentinel2-example.json")


LANDSAT_COLLECTION_EXAMPLE_URI = str(DATA_FILES / "landsat-collection-example.json")


def test_to_from_dict() -> None:
    with open(PLANET_EXAMPLE_URI) as f:
        item_dict = json.load(f)
    assert_to_from_dict(Item, item_dict)


@pytest.mark.vcr()
def test_validate_raster(ext_item: pystac.Item) -> None:
    item2 = pystac.Item.from_file(SENTINEL2_EXAMPLE_URI)
    ext_item.validate()
    item2.validate()


def test_asset_bands(ext_item: pystac.Item) -> None:
    item2 = pystac.Item.from_file(SENTINEL2_EXAMPLE_URI)

    # Get
    asset_bands = get_opt(ext_item.assets["data"].bands)
    assert len(asset_bands) == 4
    band0 = asset_bands[0]
    raster0 = RasterExtension.ext(band0)
    assert band0.nodata == 0
    assert raster0.sampling == Sampling.AREA
    assert band0.unit == "W⋅sr−1⋅m−2⋅nm−1"
    assert band0.data_type == DataType.UINT16
    assert raster0.scale == 0.01
    assert raster0.offset == 0
    assert raster0.spatial_resolution == 3

    band0_stats = get_opt(band0.statistics)
    assert band0_stats.minimum == 1962
    assert band0_stats.maximum == 32925
    assert band0_stats.mean == 8498.9400644319
    assert band0_stats.stddev == 5056.1292002722
    assert band0_stats.valid_percent == 61.09

    band0_hist = get_opt(raster0.histogram)
    assert band0_hist.count == 256
    assert band0_hist.min == 1901.288235294118
    assert band0_hist.max == 32985.71176470588
    assert len(band0_hist.buckets) == band0_hist.count

    assert ext_item.assets["metadata"].bands is None

    assert get_opt(item2.assets["B09"].bands)[0].nodata == "nan"

    # Set
    b2_band = get_opt(item2.assets["B02"].bands)[0]
    assert get_opt(b2_band.statistics).maximum == 19264
    RasterExtension.ext(b2_band).scale = 0.0001
    b2_band.nodata = NoDataStrings.INF
    assert item2.assets["B02"].to_dict()["bands"][0]["raster:scale"] == 0.0001
    assert item2.assets["B02"].to_dict()["bands"][0]["nodata"] == "inf"

    item2.validate()


def test_raster_band() -> None:
    new_stats = [
        Statistics.create(
            minimum=0, maximum=10000, mean=5000, stddev=10, valid_percent=88
        ),
        Statistics.create(minimum=-1, maximum=1, mean=0, stddev=1, valid_percent=100),
        Statistics.create(
            minimum=1, maximum=255, mean=200, stddev=3, valid_percent=100
        ),
    ]
    # new_histograms = []
    with open(DATA_FILES / "gdalinfo.json") as gdaljson_file:
        gdaljson_data = json.load(gdaljson_file)
        new_histograms = list(
            map(
                lambda band: Histogram.from_dict(band["histogram"]),
                gdaljson_data["bands"],
            )
        )
    new_bands = [
        RasterBand.create(
            nodata=1,
            unit="test1",
            statistics=new_stats[0],
            histogram=new_histograms[0],
        ),
        RasterBand.create(
            nodata=2,
            unit="test2",
            statistics=new_stats[1],
            histogram=new_histograms[1],
        ),
        RasterBand.create(
            nodata=NoDataStrings.NINF,
            unit="test3",
            statistics=new_stats[2],
            histogram=new_histograms[2],
        ),
    ]
    assert get_opt(new_bands[1].statistics).minimum == -1
    assert get_opt(new_bands[1].histogram).min == 3848.354901960784
    assert new_bands[2].nodata == "-inf"

    for s in new_stats:
        s.minimum = None
        s.maximum = None
        s.mean = None
        s.stddev = None
        s.valid_percent = None
        assert s.to_dict() == {}

    for b in new_bands:
        b.bits_per_sample = None
        b.data_type = None
        b.histogram = None
        b.nodata = None
        b.sampling = None
        b.scale = None
        b.spatial_resolution = None
        b.statistics = None
        b.unit = None
        b.offset = None
        assert len(b.properties) == 0

    new_stats[2] = Statistics(
        minimum=0, maximum=10000, mean=5000, stddev=10, valid_percent=88
    )
    new_stats[1] = Statistics(
        minimum=-1, maximum=1, mean=0, stddev=1, valid_percent=100
    )
    new_stats[0] = Statistics(
        minimum=1, maximum=255, mean=200, stddev=3, valid_percent=100
    )
    new_bands[2].apply(
        nodata=1,
        unit="test1",
        statistics=new_stats[2],
        histogram=new_histograms[0],
    )
    new_bands[1].apply(
        nodata=2,
        unit="test2",
        statistics=new_stats[1],
        histogram=new_histograms[1],
    )
    new_bands[0].apply(
        nodata=NoDataStrings.NAN,
        unit="test3",
        statistics=new_stats[0],
        histogram=new_histograms[2],
    )
    assert get_opt(new_bands[0].statistics).minimum == 1
    assert new_bands[0].nodata == "nan"


def test_extension_not_implemented(ext_item: pystac.Item) -> None:
    # Should raise exception if Item does not include extension URI
    ext_item.stac_extensions.remove(RasterExtension.get_schema_uri())

    # Should raise exception if owning Item does not include extension URI
    asset = ext_item.assets["data"]

    with pytest.raises(pystac.ExtensionNotImplemented):
        _ = RasterExtension.ext(asset)

    # Should succeed if Asset has no owner
    ownerless_asset = pystac.Asset.from_dict(asset.to_dict())
    _ = RasterExtension.ext(ownerless_asset)


def test_ext_add_to(ext_item: pystac.Item) -> None:
    ext_item.stac_extensions.remove(RasterExtension.get_schema_uri())
    asset = ext_item.assets["data"]

    _ = RasterExtension.ext(asset, add_if_missing=True)

    assert RasterExtension.get_schema_uri() in ext_item.stac_extensions


def test_should_raise_exception_when_passing_invalid_extension_object() -> None:
    with pytest.raises(
        ExtensionTypeError, match=r"^RasterExtension does not apply to type 'object'$"
    ):
        # calling it wrong on purpose so --------v
        RasterExtension.ext(object())  # type: ignore


def test_summaries_adds_uri() -> None:
    col = pystac.Collection.from_file(LANDSAT_COLLECTION_EXAMPLE_URI)
    col.stac_extensions = []
    with pytest.raises(
        pystac.ExtensionNotImplemented,
        match="Extension 'raster' is not implemented",
    ):
        RasterExtension.summaries(col, add_if_missing=False)

    RasterExtension.summaries(col, True)

    assert RasterExtension.get_schema_uri() in col.stac_extensions

    RasterExtension.remove_from(col)
    assert RasterExtension.get_schema_uri() not in col.stac_extensions


def test_collection_item_asset() -> None:
    coll = pystac.Collection.from_file(LANDSAT_COLLECTION_EXAMPLE_URI)

    assert coll.item_assets

    qa = coll.item_assets["qa"]
    ang = coll.item_assets["ang"]

    assert qa.bands is not None
    assert ang.bands is None


def test_older_extension_version(ext_item: pystac.Item) -> None:
    old = "https://stac-extensions.github.io/raster/v1.0.0/schema.json"
    new = "https://stac-extensions.github.io/raster/v2.0.0/schema.json"

    stac_extensions = set(ext_item.stac_extensions)
    stac_extensions.remove(new)
    stac_extensions.add(old)
    item_as_dict = ext_item.to_dict(include_self_link=False, transform_hrefs=False)
    item_as_dict["stac_extensions"] = list(stac_extensions)
    item = pystac.Item.from_dict(item_as_dict, migrate=False)
    assert RasterExtension.has_extension(item)
    assert old in item.stac_extensions

    migrated_item = pystac.Item.from_dict(item_as_dict, migrate=True)
    assert RasterExtension.has_extension(migrated_item)
    assert new in migrated_item.stac_extensions


def test_band_extension() -> None:
    band = pystac.Band(name="b1", nodata=0)
    raster_ext = RasterExtension.ext(band)
    raster_ext.sampling = Sampling.AREA
    raster_ext.bits_per_sample = 12
    raster_ext.spatial_resolution = 10.0
    raster_ext.scale = 0.0001
    raster_ext.offset = -0.1
    assert band.to_dict() == {
        "name": "b1",
        "nodata": 0,
        "raster:sampling": "area",
        "raster:bits_per_sample": 12,
        "raster:spatial_resolution": 10.0,
        "raster:scale": 0.0001,
        "raster:offset": -0.1,
    }
    assert raster_ext.sampling == Sampling.AREA
    raster_ext.scale = None
    assert "raster:scale" not in band.extra_fields


def test_migration_removes_uri_without_raster_fields() -> None:
    d = {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": [
            "https://stac-extensions.github.io/raster/v1.1.0/schema.json"
        ],
        "id": "item",
        "geometry": None,
        "properties": {"datetime": "2020-01-01T00:00:00Z"},
        "links": [],
        "assets": {
            "data": {
                "href": "data.tif",
                "raster:bands": [{"data_type": "uint8", "nodata": 0}],
            }
        },
    }
    item = pystac.Item.from_dict(d)
    assert item.stac_extensions == []
    assert get_opt(item.assets["data"].bands)[0].to_dict() == {
        "data_type": "uint8",
        "nodata": 0,
    }


@pytest.fixture
def v1_summaries_collection_dict(collection: pystac.Collection) -> dict[str, Any]:
    d = collection.to_dict(include_self_link=False)
    d["stac_extensions"] = [
        "https://stac-extensions.github.io/raster/v1.1.0/schema.json"
    ]
    d["summaries"] = {"raster:bands": [{"data_type": "uint16", "scale": 0.0001}]}
    return d


def test_migrates_v1_summaries(v1_summaries_collection_dict: dict[str, Any]) -> None:
    col = pystac.Collection.from_dict(v1_summaries_collection_dict)
    assert RasterExtension.get_schema_uri() in col.stac_extensions
    assert col.summaries.get_list("raster:bands") is None
    assert col.summaries.get_list("bands") == [
        {"data_type": "uint16", "raster:scale": 0.0001}
    ]


def test_v1_bands_accessors_raise(
    ext_item: pystac.Item, v1_summaries_collection_dict: dict[str, Any]
) -> None:
    asset = ext_item.assets["data"]
    with pytest.raises(AttributeError, match="RasterExtension.bands was removed"):
        RasterExtension.ext(asset).bands
    with pytest.raises(AttributeError, match="RasterExtension.bands was removed"):
        RasterExtension.ext(asset).bands = [RasterBand.create(scale=2.0)]
    with pytest.raises(TypeError, match="RasterExtension.apply was removed"):
        RasterExtension.ext(asset).apply([RasterBand.create(scale=2.0)])
    col = pystac.Collection.from_dict(v1_summaries_collection_dict)
    with pytest.raises(
        AttributeError, match="SummariesRasterExtension.bands was removed"
    ):
        RasterExtension.summaries(col).bands
    with pytest.raises(
        AttributeError, match="SummariesRasterExtension.bands was removed"
    ):
        RasterExtension.summaries(col).bands = [RasterBand.create(scale=2.0)]
    assert "raster:bands" not in asset.extra_fields
    assert get_opt(asset.bands)[0].extra_fields["raster:scale"] == 0.01


def test_v1_bands_error_shows_new_approach(ext_item: pystac.Item) -> None:
    with pytest.raises(AttributeError, match=r"asset\.bands\[0\]\.ext\.raster\.scale"):
        ext_item.assets["data"].ext.raster.bands


def test_item_ext(ext_item: pystac.Item) -> None:
    ext = RasterExtension.ext(ext_item)
    ext.scale = 2.0
    ext.sampling = Sampling.POINT
    assert ext_item.properties["raster:scale"] == 2.0
    assert RasterExtension.ext(ext_item).sampling == Sampling.POINT


def test_data_value_classes_are_from_core() -> None:
    from pystac import common_metadata

    assert DataType is common_metadata.DataType
    assert NoDataStrings is common_metadata.NoDataStrings
    assert Statistics is common_metadata.Statistics
    assert Statistics.create(minimum=0, count=2) == Statistics(minimum=0, count=2)
