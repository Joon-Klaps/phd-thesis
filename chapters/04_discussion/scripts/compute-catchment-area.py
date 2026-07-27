"""Compute land areas for the Lassa-endemic countries and the Edo/Ondo catchment
from Natural Earth 1:10m boundaries.

Areas are computed two independent ways as a cross-check:
  1. geodesic on the WGS84 ellipsoid (pyproj.Geod), which needs no projection;
  2. Africa Albers Equal Area Conic (ESRI:102022), a standard equal-area CRS.

Natural Earth is public domain (naturalearthdata.com).
"""

import io
import zipfile
from pathlib import Path

import geopandas as gpd
import requests
from pyproj import Geod

CDN = "https://naciscdn.org/naturalearth/10m/cultural"
CACHE = Path(__file__).resolve().parent.parent / "data" / "geo" / "naturalearth"
COUNTRIES = ["Nigeria", "Guinea", "Benin", "Liberia", "Sierra Leone", "Togo"]
STATES = ["Edo", "Ondo"]
EUROPE = ["Belgium", "Luxembourg", "Netherlands"]
GEOD = Geod(ellps="WGS84")
ALBERS = "ESRI:102022"  # Africa Albers Equal Area Conic


def fetch(name: str) -> gpd.GeoDataFrame:
    target = CACHE / name
    if not target.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        r = requests.get(f"{CDN}/{name}.zip", timeout=120)
        r.raise_for_status()
        zipfile.ZipFile(io.BytesIO(r.content)).extractall(target)
    return gpd.read_file(target)


def geodesic_km2(geom) -> float:
    """Exact area on the WGS84 ellipsoid; handles holes and multipart geometries."""
    return abs(GEOD.geometry_area_perimeter(geom)[0]) / 1e6


def albers_km2(gdf: gpd.GeoDataFrame) -> gpd.GeoSeries:
    return gdf.to_crs(ALBERS).area / 1e6


def summarise(gdf: gpd.GeoDataFrame, label_col: str, title: str) -> float:
    gdf = gdf.copy()
    gdf["geodesic"] = gdf.geometry.map(geodesic_km2)
    gdf["albers"] = albers_km2(gdf)
    print(f"\n{title}")
    print(f"{'':<16}{'geodesic':>12}{'albers':>12}{'diff':>8}")
    for _, r in gdf.sort_values("geodesic", ascending=False).iterrows():
        d = (r.albers - r.geodesic) / r.geodesic * 100
        print(f"{r[label_col]:<16}{r.geodesic:>12,.0f}{r.albers:>12,.0f}{d:>7.2f}%")
    total = gdf["geodesic"].sum()
    print(f"{'TOTAL':<16}{total:>12,.0f}{gdf['albers'].sum():>12,.0f}")
    return total


admin0 = fetch("ne_10m_admin_0_countries")
admin1 = fetch("ne_10m_admin_1_states_provinces")

endemic = admin0[admin0.NAME.isin(COUNTRIES)]
assert len(endemic) == len(COUNTRIES), sorted(set(COUNTRIES) - set(endemic.NAME))
endemic_total = summarise(endemic, "NAME", "Lassa-endemic countries (Natural Earth 10m)")

eu = admin0[admin0.NAME.isin(EUROPE)]
eu_total = summarise(eu, "NAME", "European comparators")

ng = admin1[(admin1.admin == "Nigeria") & (admin1.name.isin(STATES))]
assert len(ng) == len(STATES), sorted(set(STATES) - set(ng.name))
catchment = summarise(ng, "name", "ISTH catchment states")

bel_lux = eu[eu.NAME.isin(["Belgium", "Luxembourg"])].geometry.map(geodesic_km2).sum()
print(f"\nBelgium + Luxembourg : {bel_lux:>12,.0f} km2")
print(f"Edo + Ondo           : {catchment:>12,.0f} km2")
print(f"  ratio to Bel+Lux   : {catchment / bel_lux:>12.3f}")
print(f"Six endemic countries: {endemic_total:>12,.0f} km2")
print(f"Catchment share      : {catchment / endemic_total * 100:>12.2f}%")
