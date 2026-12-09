from pystac.utils import StringEnum


class AssetRole(StringEnum):
    """A list of common roles that can be used in STAC Asset and ItemAssetDefinition
    metadata.

    See :stac-spec:`Asset Roles <best-practices.md#asset-roles>` in the STAC Best
    Practices for details.
    """

    DATA = "data"
    DATA_MASK = "data-mask"
    DATE = "date"
    GRAPHIC = "graphic"
    ISO_19115 = "iso-19115"
    LAND_WATER = "land-water"
    METADATA = "metadata"
    OVERVIEW = "overview"
    SNOW_ICE = "snow-ice"
    THUMBNAIL = "thumbnail"
    VISUAL = "visual"
    WATER_MASK = "water-mask"
