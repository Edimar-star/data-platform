"""Geographic and ecological definitions for monitored wildfire regions."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RegionSpec:
    slug: str
    label: str
    country: str
    biome: str
    lat: float
    lon: float
    lat_spread: float
    lon_spread: float
    peak_dry_month: int
    base_temp_c: float
    temp_amp_c: float
    base_humidity: float
    base_ndvi: float
    base_wind_kmh: float
    fire_bias: float

    def to_dict(self) -> dict:
        return asdict(self)


REGIONS: tuple[RegionSpec, ...] = (
    RegionSpec(
        slug="california_sierra",
        label="Sierra Nevada",
        country="USA",
        biome="Mediterranean Conifer",
        lat=38.35,
        lon=-120.35,
        lat_spread=1.35,
        lon_spread=1.15,
        peak_dry_month=8,
        base_temp_c=19.5,
        temp_amp_c=11.5,
        base_humidity=44.0,
        base_ndvi=0.52,
        base_wind_kmh=19.0,
        fire_bias=-2.15,
    ),
    RegionSpec(
        slug="amazon_arc",
        label="Arc of Deforestation",
        country="Brazil",
        biome="Tropical Forest Edge",
        lat=-9.85,
        lon=-56.40,
        lat_spread=1.80,
        lon_spread=2.40,
        peak_dry_month=9,
        base_temp_c=28.5,
        temp_amp_c=3.2,
        base_humidity=66.0,
        base_ndvi=0.76,
        base_wind_kmh=11.5,
        fire_bias=-2.35,
    ),
    RegionSpec(
        slug="orinoquia_colombia",
        label="Orinoquia & Macarena",
        country="Colombia",
        biome="Savanna & Foothills",
        lat=3.45,
        lon=-73.05,
        lat_spread=1.40,
        lon_spread=1.85,
        peak_dry_month=2,
        base_temp_c=27.8,
        temp_amp_c=2.8,
        base_humidity=64.0,
        base_ndvi=0.69,
        base_wind_kmh=13.5,
        fire_bias=-2.40,
    ),
    RegionSpec(
        slug="iberian_west",
        label="Oeste Iberico",
        country="Spain / Portugal",
        biome="Mediterranean Scrubland",
        lat=40.35,
        lon=-7.15,
        lat_spread=1.45,
        lon_spread=1.35,
        peak_dry_month=8,
        base_temp_c=18.2,
        temp_amp_c=10.8,
        base_humidity=48.0,
        base_ndvi=0.47,
        base_wind_kmh=18.0,
        fire_bias=-2.25,
    ),
    RegionSpec(
        slug="patagonia_andes",
        label="Patagonia Andina",
        country="Chile / Argentina",
        biome="Temperate Andean Forest",
        lat=-41.65,
        lon=-71.40,
        lat_spread=1.60,
        lon_spread=0.95,
        peak_dry_month=2,
        base_temp_c=12.4,
        temp_amp_c=8.5,
        base_humidity=55.0,
        base_ndvi=0.61,
        base_wind_kmh=24.5,
        fire_bias=-2.65,
    ),
    RegionSpec(
        slug="sierra_madre",
        label="Sierra Madre Occidental",
        country="Mexico",
        biome="Pine-Oak Montane",
        lat=24.85,
        lon=-106.10,
        lat_spread=1.70,
        lon_spread=1.30,
        peak_dry_month=5,
        base_temp_c=22.0,
        temp_amp_c=7.8,
        base_humidity=45.0,
        base_ndvi=0.54,
        base_wind_kmh=16.5,
        fire_bias=-2.20,
    ),
)

REGION_BY_SLUG: dict[str, RegionSpec] = {r.slug: r for r in REGIONS}
