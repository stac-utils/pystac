import json
from pathlib import Path

import pytest
from pytest_pystac.plugin import assert_to_from_dict

import pystac
from pystac import ExtensionTypeError, Item
from pystac.errors import ExtensionNotImplemented, RequiredPropertyMissing
from pystac.extensions.eo import PREFIX, SNOW_COVER_PROP, Band, EOExtension
from pystac.extensions.projection import ProjectionExtension
from pystac.serialization import identify_stac_object, migrate_to_latest
from pystac.summaries import RangeSummary
from pystac.utils import get_opt

DATA_FILES = Path(__file__).resolve().parent / "data-files"


def test_band_create() -> None:
    band = Band.create(
        name="B01",
        common_name="red",
        description=Band.band_description("red"),
        center_wavelength=0.65,
        full_width_half_max=0.1,
        solar_illumination=42.0,
    )

    assert band.name == "B01"
    assert band.common_name == "red"
    assert band.description, "Common name: red == Range: 0.6 to 0.7"
    assert band.center_wavelength == 0.65
    assert band.full_width_half_max == 0.1
    assert band.solar_illumination == 42.0
    assert band.__repr__() == "<Band name=B01>"


def test_band_description_unknown_band() -> None:
    desc = Band.band_description("rainbow")
    assert desc is None


LANDSAT_EXAMPLE_URI = str(DATA_FILES / "eo-landsat-example.json")
BANDS_IN_ITEM_URI = str(DATA_FILES / "sample-bands-in-item-properties.json")
EO_COLLECTION_URI = str(DATA_FILES / "eo-collection.json")
S2_ITEM_URI = str(DATA_FILES / "eo-sentinel2-item.json")
PLAIN_ITEM = str(DATA_FILES / "item/sample-item.json")


def test_to_from_dict() -> None:
    with open(LANDSAT_EXAMPLE_URI) as f:
        item_dict = json.load(f)
    assert_to_from_dict(Item, item_dict)


def test_from_file_to_dict(ext_item_uri: str, ext_item: pystac.Item) -> None:
    with open(ext_item_uri) as f:
        d = json.load(f)
    actual = ext_item.to_dict(include_self_link=False)
    assert actual == migrate_to_latest(d, identify_stac_object(d))


def test_add_to() -> None:
    item = Item.from_file(PLAIN_ITEM)
    assert EOExtension.get_schema_uri() not in item.stac_extensions

    # Check that the URI gets added to stac_extensions
    EOExtension.add_to(item)
    assert EOExtension.get_schema_uri() in item.stac_extensions

    # Check that the URI only gets added once, regardless of how many times add_to
    # is called.
    EOExtension.add_to(item)
    EOExtension.add_to(item)

    eo_uris = [
        uri for uri in item.stac_extensions if uri == EOExtension.get_schema_uri()
    ]
    assert len(eo_uris) == 1


def test_validate_eo() -> None:
    item = pystac.Item.from_file(LANDSAT_EXAMPLE_URI)
    item2 = pystac.Item.from_file(BANDS_IN_ITEM_URI)
    item.validate()
    item2.validate()


def test_bands() -> None:
    item = pystac.Item.from_file(BANDS_IN_ITEM_URI)

    # Get
    assert "eo:bands" not in item.properties
    assert item.bands is None
    bands = get_opt(item.assets["analytic"].bands)
    assert [band.name for band in bands] == ["band1", "band2", "band3", "band4"]

    # Set
    new_bands = []
    for common_name in ["red", "green", "blue"]:
        band = pystac.Band(
            name=common_name, description=Band.band_description(common_name)
        )
        EOExtension.ext(band).common_name = common_name
        new_bands.append(band)

    item.bands = new_bands
    assert "Common name: red, Range: 0.6 to 0.7" == get_opt(item.bands)[0].description
    assert item.to_dict()["properties"]["bands"][0]["eo:common_name"] == "red"
    item.validate()


def test_asset_bands_s2() -> None:
    item = pystac.Item.from_file(S2_ITEM_URI)
    assert item.get_assets()["mtd"].bands is None


def test_asset_bands() -> None:
    item = pystac.Item.from_file(LANDSAT_EXAMPLE_URI)

    # Get
    b1_bands = get_opt(item.assets["B1"].bands)
    assert len(b1_bands) == 1
    assert b1_bands[0].name == "B1"
    assert EOExtension.ext(b1_bands[0]).solar_illumination == 2000

    assert item.assets["index"].bands is None

    # Set
    b2_band = get_opt(item.assets["B2"].bands)[0]
    assert b2_band.name == "B2"
    EOExtension.ext(b2_band).solar_illumination = 1900
    assert item.assets["B2"].to_dict()["bands"][0]["eo:solar_illumination"] == 1900

    item.validate()


def test_cloud_cover() -> None:
    item = pystac.Item.from_file(LANDSAT_EXAMPLE_URI)

    # Get
    assert "eo:cloud_cover" in item.properties
    cloud_cover = EOExtension.ext(item).cloud_cover
    assert cloud_cover == 78

    # Set
    EOExtension.ext(item).cloud_cover = 50
    assert item.properties["eo:cloud_cover"] == 50

    # Get from Asset
    b2_asset = item.assets["B2"]
    assert EOExtension.ext(b2_asset).cloud_cover == EOExtension.ext(item).cloud_cover

    b3_asset = item.assets["B3"]
    assert EOExtension.ext(b3_asset).cloud_cover == 20

    # Set on Asset
    EOExtension.ext(b2_asset).cloud_cover = 10
    assert EOExtension.ext(b2_asset).cloud_cover == 10

    item.validate()


def test_summaries() -> None:
    col = pystac.Collection.from_file(EO_COLLECTION_URI)
    eo_summaries = EOExtension.summaries(col)

    # Get

    cloud_cover_summaries = eo_summaries.cloud_cover
    assert cloud_cover_summaries is not None
    assert cloud_cover_summaries.minimum == 0.0
    assert cloud_cover_summaries.maximum == 80.0

    snow_cover_summaries = eo_summaries.snow_cover
    assert snow_cover_summaries is not None
    assert snow_cover_summaries.minimum == 0.0
    assert snow_cover_summaries.maximum == 80.0

    # Set

    eo_summaries.cloud_cover = RangeSummary(1.0, 2.0)
    eo_summaries.snow_cover = RangeSummary(4.0, 23)

    col_dict = col.to_dict()
    assert col_dict["summaries"]["eo:cloud_cover"]["minimum"] == 1.0
    assert col_dict["summaries"]["eo:snow_cover"]["minimum"] == 4.0


def test_summaries_adds_uri() -> None:
    col = pystac.Collection.from_file(EO_COLLECTION_URI)
    col.stac_extensions = []
    with pytest.raises(
        pystac.ExtensionNotImplemented, match="Extension 'eo' is not implemented"
    ):
        EOExtension.summaries(col, add_if_missing=False)

    EOExtension.summaries(col, add_if_missing=True)

    assert EOExtension.get_schema_uri() in col.stac_extensions

    EOExtension.remove_from(col)
    assert EOExtension.get_schema_uri() not in col.stac_extensions


def test_read_pre_09_fields_into_common_metadata() -> None:
    eo_item = pystac.Item.from_file(
        str(DATA_FILES / "examples/0.8.1/item-spec/examples/landsat8-sample.json")
    )

    assert eo_item.common_metadata.platform == "landsat-8"
    assert eo_item.common_metadata.instruments == ["oli_tirs"]


def test_reads_asset_bands_in_pre_1_0_version() -> None:
    item = pystac.Item.from_file(
        str(DATA_FILES / "examples/0.9.0/item-spec/examples/landsat8-sample.json")
    )

    bands = get_opt(item.assets["B9"].bands)

    assert len(bands) == 1
    assert EOExtension.ext(bands[0]).common_name == "cirrus"


def test_reads_gsd_in_pre_1_0_version() -> None:
    eo_item = pystac.Item.from_file(
        str(DATA_FILES / "examples/0.9.0/item-spec/examples/landsat8-sample.json")
    )

    assert eo_item.common_metadata.gsd == 30.0


def test_item_apply() -> None:
    item = pystac.Item.from_file(LANDSAT_EXAMPLE_URI)
    eo_ext = EOExtension.ext(item)

    assert eo_ext.cloud_cover == 78

    eo_ext.apply(cloud_cover=15, snow_cover=5)
    assert eo_ext.cloud_cover == 15
    assert eo_ext.snow_cover == 5


def test_extend_invalid_object() -> None:
    link = pystac.Link("child", "https://some-domain.com/some/path/to.json")

    with pytest.raises(pystac.ExtensionTypeError):
        EOExtension.ext(link)  # type: ignore


def test_extension_not_implemented() -> None:
    # Should raise exception if Item does not include extension URI
    item = pystac.Item.from_file(PLAIN_ITEM)

    with pytest.raises(pystac.ExtensionNotImplemented):
        _ = EOExtension.ext(item)

    # Should raise exception if owning Item does not include extension URI
    asset = item.assets["thumbnail"]

    with pytest.raises(pystac.ExtensionNotImplemented):
        _ = EOExtension.ext(asset)

    # Should succeed if Asset has no owner
    ownerless_asset = pystac.Asset.from_dict(asset.to_dict())
    _ = EOExtension.ext(ownerless_asset)


def test_item_ext_add_to() -> None:
    item = pystac.Item.from_file(PLAIN_ITEM)
    assert EOExtension.get_schema_uri() not in item.stac_extensions

    _ = EOExtension.ext(item, add_if_missing=True)

    assert EOExtension.get_schema_uri() in item.stac_extensions


def test_asset_ext_add_to() -> None:
    item = pystac.Item.from_file(PLAIN_ITEM)
    assert EOExtension.get_schema_uri() not in item.stac_extensions
    asset = item.assets["thumbnail"]

    _ = EOExtension.ext(asset, add_if_missing=True)

    assert EOExtension.get_schema_uri() in item.stac_extensions


def test_asset_ext_add_to_ownerless_asset() -> None:
    item = pystac.Item.from_file(PLAIN_ITEM)
    asset_dict = item.assets["thumbnail"].to_dict()
    asset = pystac.Asset.from_dict(asset_dict)

    with pytest.raises(pystac.STACError):
        _ = EOExtension.ext(asset, add_if_missing=True)


def test_should_raise_exception_when_passing_invalid_extension_object() -> None:
    with pytest.raises(
        ExtensionTypeError, match=r"^EOExtension does not apply to type 'object'$"
    ):
        # calling it wrong purposely -------v
        EOExtension.ext(object())  # type: ignore


def test_migration() -> None:
    item_0_8_path = str(
        DATA_FILES / "examples/0.8.1/item-spec/examples/sentinel2-sample.json"
    )
    with open(item_0_8_path) as src:
        item_dict = json.load(src)

    assert "eo:epsg" in item_dict["properties"]

    item = Item.from_file(item_0_8_path)

    assert "eo:epsg" not in item.properties
    assert "proj:code" in item.properties
    assert ProjectionExtension.get_schema_uri() in item.stac_extensions
    assert item.ext.proj.epsg == item_dict["properties"]["eo:epsg"]


@pytest.fixture
def ext_item_uri() -> str:
    return str(DATA_FILES / "eo-landsat-example.json")


@pytest.fixture
def ext_item(ext_item_uri: str) -> pystac.Item:
    return pystac.Item.from_file(ext_item_uri)


@pytest.mark.parametrize("field", ["cloud_cover", "snow_cover"])
def test_get_field(ext_item: pystac.Item, field: str) -> None:
    prop = ext_item.properties[f"{PREFIX}{field}"]
    attr = getattr(EOExtension.ext(ext_item), field)

    assert attr is not None
    assert attr == prop


@pytest.mark.parametrize(
    "field,value",
    [
        ("cloud_cover", 7.8),
        ("snow_cover", 99),
    ],
)
def test_set_field(ext_item: pystac.Item, field: str, value) -> None:  # type: ignore
    original = ext_item.properties[f"{PREFIX}{field}"]
    setattr(EOExtension.ext(ext_item), field, value)
    new = ext_item.properties[f"{PREFIX}{field}"]

    assert new != original
    assert new == value
    assert ext_item.validate()


def test_snow_cover_set_to_none_pops_from_dict(ext_item: pystac.Item) -> None:
    assert SNOW_COVER_PROP in ext_item.properties

    EOExtension.ext(ext_item).snow_cover = None
    assert SNOW_COVER_PROP not in ext_item.properties


def test_snow_cover_raises_informative_error(ext_item: pystac.Item) -> None:
    with pytest.raises(ValueError, match="must be number"):
        EOExtension.ext(ext_item).snow_cover = True

    with pytest.raises(ValueError, match="must be between 0 and 100"):
        EOExtension.ext(ext_item).snow_cover = 100.5


def test_older_extension_version(ext_item: Item) -> None:
    old = "https://stac-extensions.github.io/eo/v1.0.0/schema.json"
    new = "https://stac-extensions.github.io/eo/v2.0.0/schema.json"

    stac_extensions = set(ext_item.stac_extensions)
    stac_extensions.remove(new)
    stac_extensions.add(old)
    item_as_dict = ext_item.to_dict(include_self_link=False, transform_hrefs=False)
    item_as_dict["stac_extensions"] = list(stac_extensions)
    item = Item.from_dict(item_as_dict, migrate=False)
    assert EOExtension.has_extension(item)
    assert old in item.stac_extensions

    migrated_item = pystac.Item.from_dict(item_as_dict, migrate=True)
    assert EOExtension.has_extension(migrated_item)
    assert new in migrated_item.stac_extensions


@pytest.mark.parametrize(
    "filter,count",
    [
        (dict(), 11),
        ({"name": "B4"}, 1),
        ({"common_name": "blue"}, 1),
        ({"name": "B4", "common_name": "red"}, 1),
        ({"name": "B4", "common_name": "green"}, 0),
    ],
)
def test_get_assets(ext_item: pystac.Item, filter: dict[str, str], count: int) -> None:
    assets = EOExtension.ext(ext_item).get_assets(**filter)  # type:ignore
    assert len(assets) == count


def test_get_assets_works_even_if_band_info_is_incomplete(
    ext_item: pystac.Item,
) -> None:
    b4_band = get_opt(ext_item.assets["B4"].bands)[0]
    name = b4_band.name
    b4_band.name = None
    b2_band = get_opt(ext_item.assets["B2"].bands)[0]
    common_name = b2_band.extra_fields.pop("eo:common_name")

    eo_ext = EOExtension.ext(ext_item)

    assets = eo_ext.get_assets(name=name)  # type:ignore
    assert len(assets) == 0

    assets = eo_ext.get_assets(common_name=common_name)  # type:ignore
    assert len(assets) == 0


def test_exception_should_include_hint_if_obj_is_collection(
    collection: pystac.Collection,
) -> None:
    with pytest.raises(
        ExtensionTypeError,
        match="Hint: Did you mean to use `EOExtension.summaries` instead?",
    ):
        EOExtension.ext(collection)  # type:ignore


def test_ext_syntax(ext_item: pystac.Item) -> None:
    assert ext_item.ext.eo.cloud_cover == 78
    assert get_opt(ext_item.assets["B1"].bands)[0].ext.eo.common_name == "coastal"


def test_ext_syntax_remove(ext_item: pystac.Item) -> None:
    ext_item.ext.remove("eo")
    assert ext_item.ext.has("eo") is False
    with pytest.raises(ExtensionNotImplemented):
        ext_item.ext.eo


def test_ext_syntax_add(item: pystac.Item) -> None:
    item.ext.add("eo")
    assert item.ext.has("eo") is True
    assert isinstance(item.ext.eo, EOExtension)


def test_required_property_missing() -> None:
    # https://github.com/stac-utils/pystac/issues/1402
    with pytest.raises(RequiredPropertyMissing):
        Band({"common_name": "coastal"}).name


def test_unnecessary_migrations_not_performed(ext_item: Item) -> None:
    item_as_dict = ext_item.to_dict(include_self_link=False, transform_hrefs=False)
    item_as_dict["stac_version"] = "1.0.0"
    item_as_dict["properties"]["eo:bands"] = [{"name": "B1", "common_name": "coastal"}]

    item = Item.from_dict(item_as_dict)

    migrated_item = pystac.Item.from_dict(item_as_dict, migrate=True)

    assert item.properties == migrated_item.properties
    assert len(item.assets) == len(migrated_item.assets)
    for key, value in item.assets.items():
        assert value.to_dict() == migrated_item.assets[key].to_dict()


def test_band_extension() -> None:
    band = pystac.Band(name="B4")
    eo_ext = EOExtension.ext(band)
    eo_ext.common_name = "red"
    eo_ext.center_wavelength = 0.66
    eo_ext.full_width_half_max = 0.04
    eo_ext.solar_illumination = 1500.0
    assert band.to_dict() == {
        "name": "B4",
        "eo:common_name": "red",
        "eo:center_wavelength": 0.66,
        "eo:full_width_half_max": 0.04,
        "eo:solar_illumination": 1500.0,
    }
    eo_ext.common_name = None
    assert "eo:common_name" not in band.extra_fields


def test_get_assets_ignores_bands_inherited_from_item(ext_item: pystac.Item) -> None:
    ext_item.bands = [pystac.Band(name="B1", extra_fields={"eo:common_name": "x"})]
    assert ext_item.assets["thumbnail"].bands is ext_item.bands
    assert "thumbnail" not in EOExtension.ext(ext_item).get_assets()  # type:ignore


def test_migrates_v1_bands_in_stac_1_1_item(ext_item: pystac.Item) -> None:
    d = ext_item.to_dict(include_self_link=False, transform_hrefs=False)
    d["stac_extensions"] = [
        "https://stac-extensions.github.io/eo/v1.1.0/schema.json"
        if "/eo/" in uri
        else uri
        for uri in d["stac_extensions"]
    ]
    for asset in d["assets"].values():
        if bands := asset.pop("bands", None):
            asset["eo:bands"] = [
                {k.removeprefix(PREFIX): v for k, v in band.items()} for band in bands
            ]
    item = pystac.Item.from_dict(d)
    assert "https://stac-extensions.github.io/eo/v2.0.0/schema.json" in (
        item.stac_extensions
    )
    assert "eo:bands" not in item.assets["B1"].extra_fields
    assert get_opt(item.assets["B1"].bands)[0].extra_fields["eo:common_name"] == (
        "coastal"
    )


def test_migration_keeps_v1_uri_on_band_count_mismatch(ext_item: pystac.Item) -> None:
    old = "https://stac-extensions.github.io/eo/v1.1.0/schema.json"
    d = ext_item.to_dict(include_self_link=False, transform_hrefs=False)
    d["stac_extensions"] = [
        old if "/eo/" in uri else uri for uri in d["stac_extensions"]
    ]
    d["assets"]["B1"]["eo:bands"] = [{"name": "a"}, {"name": "b"}]
    with pytest.warns(UserWarning, match="Not migrating eo:bands"):
        item = pystac.Item.from_dict(d)
    assert old in item.stac_extensions
    assert len(item.assets["B1"].extra_fields["eo:bands"]) == 2


def test_migration_removes_uri_without_eo_fields() -> None:
    d = {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": ["https://stac-extensions.github.io/eo/v1.1.0/schema.json"],
        "id": "item",
        "geometry": None,
        "properties": {"datetime": "2020-01-01T00:00:00Z"},
        "links": [],
        "assets": {"data": {"href": "data.tif", "eo:bands": [{"name": "B1"}]}},
    }
    item = pystac.Item.from_dict(d)
    assert item.stac_extensions == []
    assert get_opt(item.assets["data"].bands)[0].to_dict() == {"name": "B1"}


def test_migrates_v1_summaries() -> None:
    col = pystac.Collection.from_file(EO_COLLECTION_URI)
    assert EOExtension.get_schema_uri() in col.stac_extensions
    assert col.summaries.get_list("eo:bands") is None
    assert get_opt(col.summaries.get_list("bands"))[0] == {
        "name": "B1",
        "eo:common_name": "coastal",
        "eo:center_wavelength": 0.44,
        "eo:full_width_half_max": 0.02,
    }


def test_v1_bands_accessors_raise(ext_item: pystac.Item) -> None:
    asset = ext_item.assets["B1"]
    with pytest.raises(AttributeError, match="EOExtension.bands was removed"):
        EOExtension.ext(asset).bands
    with pytest.raises(AttributeError, match="EOExtension.bands was removed"):
        EOExtension.ext(asset).bands = [Band.create(name="B1")]
    with pytest.raises(TypeError, match="bands argument of EOExtension.apply"):
        EOExtension.ext(asset).apply(bands=[Band.create(name="B1")])
    col = pystac.Collection.from_file(EO_COLLECTION_URI)
    with pytest.raises(AttributeError, match="SummariesEOExtension.bands was removed"):
        EOExtension.summaries(col).bands
    with pytest.raises(AttributeError, match="SummariesEOExtension.bands was removed"):
        EOExtension.summaries(col).bands = [Band.create(name="B1")]
    assert "eo:bands" not in asset.extra_fields
    assert get_opt(asset.bands)[0].name == "B1"


def test_v1_bands_error_shows_new_approach(ext_item: pystac.Item) -> None:
    with pytest.raises(
        AttributeError, match=r"asset\.bands\[0\]\.ext\.eo\.common_name"
    ):
        ext_item.assets["B1"].ext.eo.bands
