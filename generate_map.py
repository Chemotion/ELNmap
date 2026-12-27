"""Draw maps of Chemotion ELN instances from data/plotted_locations.json.

usage: python generate_map.py [europe|germany|nogermany|interactive ...]

Without arguments, all four maps are generated.
"""
import argparse
import json
import math
from pathlib import Path

import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from shapely.geometry import MultiPolygon, box

matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402  (backend must be chosen first)

# --- settings that may be changed ---------------------------------------------
# stage -> (color, marker on the static maps), in the order used by the legend
STAGES = {
    "Production": ("#1f66c1", "o"),
    "Trial": ("#d9500f", "D"),
    "Contacted": ("#00856b", "s"),
}
HIDDEN_STAGES = {"Contacted"}  # kept in the list, but not shown on any map
LAND_COLOR = "#d5dae1"  # countries / states with at least one entry
OTHER_LAND_COLOR = "#eceff2"  # everything else
# The static maps are drawn at the size at which they are used on slides and
# posters, about half a postcard. Font and marker sizes, in points, are therefore
# the ones that the reader gets to see.
FONT_SIZE = 7.5
STATIC_MAPS = {
    # width: in mm; marker: diameter for one installation, the area grows with the
    # number; number: font size of the number on the marker; gap: between markers,
    # in points, negative to let them overlap; detail: of the borders, in metres;
    # margin: additional space on the left for the legend, relative to the map
    "europe": {"width": 105, "marker": 4.6, "number": 5.5, "gap": -0.8,
               "detail": 4000, "margin": 0},
    "nogermany": {"width": 105, "marker": 6.5, "number": 6.5, "gap": 0.5,
                  "detail": 4000, "margin": 0},
    "germany": {"width": 74, "marker": 6.5, "number": 6.5, "gap": 0.5,
                "detail": 1200, "margin": 0.1},
}
NOT_ON_STATIC_MAPS = {"TR"}  # would stretch the maps; part of the dynamic map
PADDING = 90_000  # static maps: space around the outermost markers, in metres
FAN_OUT = 0.3  # distance, in degrees, between entries placed at the same spot

# --- files --------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
TEMPLATES = ROOT / "templates"
FONT = DATA / "OpenSans-Bold.ttf"
COUNTRIES = DATA / "NUTS_RG_01M_2021_4326_LEVL_0.geojson"
STATES = DATA / "NUTS_RG_01M_2021_4326_LEVL_1.geojson"
REGIONS = DATA / "NUTS_RG_01M_2021_4326_LEVL_3.geojson"
CITIES = DATA / "ne_10m_populated_places_simple.geojson"

LONLAT = "EPSG:4326"
EUROPE = "EPSG:3035"  # equal-area projection for Europe, in metres
# NUTS uses UK and EL where ISO (and hence Natural Earth) uses GB and GR
ISO_TO_NUTS = {"GB": "UK", "GR": "EL"}
KEYS = {"common_name", "id_name", "stage", "num_users", "country_code"}


def nuts_code(code):
    return ISO_TO_NUTS.get(code, code)


def read_locations():
    """Read and check all entries, return those to be shown."""
    entries = json.loads((DATA / "plotted_locations.json").read_text("utf-8"))
    problems = []
    for number, entry in enumerate(entries, 1):
        name = entry.get("common_name", f"entry {number}")
        if missing := KEYS - entry.keys():
            problems.append(f"{name}: missing {', '.join(sorted(missing))}")
            continue
        if entry["stage"] not in STAGES:
            problems.append(f"{name}: unknown stage {entry['stage']!r}")
        if type(entry["num_users"]) is not int or entry["num_users"] < 1:
            problems.append(f"{name}: num_users must be a whole number above 0")
    if problems:
        raise SystemExit("plotted_locations.json:\n  " + "\n  ".join(problems))
    shown = [entry for entry in entries if entry["stage"] not in HIDDEN_STAGES]
    if not shown:
        raise SystemExit("plotted_locations.json: no entries to show")
    return pd.DataFrame(shown)


def place(locations):
    """Look up coordinates: NUTS level 3 regions first, then Natural Earth."""
    regions = gpd.read_file(REGIONS)
    regions = regions[regions.NUTS_NAME.isin(locations.id_name)].to_crs(EUROPE)
    regions["geometry"] = regions.centroid
    regions = regions.to_crs(LONLAT)
    cities = gpd.read_file(CITIES).to_crs(LONLAT)
    gazetteer = pd.concat([
        pd.DataFrame({"name": regions.NUTS_NAME, "country": regions.CNTR_CODE,
                      "lon": regions.geometry.x, "lat": regions.geometry.y}),
        pd.DataFrame({"name": cities.ls_name, "country": cities.iso_a2.map(nuts_code),
                      "lon": cities.geometry.x, "lat": cities.geometry.y}),
    ], ignore_index=True)

    placed, unknown = [], []
    for entry in locations.itertuples():
        named = gazetteer[gazetteer.name == entry.id_name]
        if named.empty:
            unknown.append(f"{entry.common_name} (id_name {entry.id_name!r})")
            continue
        code = nuts_code(entry.country_code)
        match = named[named.country == code]
        if match.empty:
            match = named
            print(f"WARNING: {entry.common_name}: no {entry.id_name!r} in country "
                  f"{entry.country_code!r}, using the one in {named.iloc[0].country!r}")
        placed.append(match.iloc[0][["country", "lon", "lat"]])
    if unknown:
        raise SystemExit("Could not place on the map:\n  " + "\n  ".join(unknown))
    placed = pd.DataFrame(placed).set_index(locations.index)
    locations = locations.join(placed.astype({"lon": float, "lat": float}))

    # entries in the same region would hide each other: arrange them in a circle
    for _, group in locations.groupby(["lon", "lat"]):
        if len(group) == 1:
            continue
        print(f"WARNING: same position, drawn side by side: {', '.join(group.common_name)}")
        for step, idx in enumerate(group.index):
            angle = 2 * math.pi * step / len(group)
            lat = group.lat[idx]
            locations.loc[idx, "lat"] = lat + FAN_OUT / 2 * math.sin(angle)
            locations.loc[idx, "lon"] += (
                FAN_OUT / 2 * math.cos(angle) / math.cos(math.radians(lat)))
    return locations


def spread(positions, radii, gap):
    """Move markers apart until they are legible, but no further than needed."""
    moved = positions.copy()
    wanted = radii[:, None] + radii[None, :] + gap
    for _ in range(500):
        delta = moved[:, None] - moved[None, :]
        distance = np.hypot(delta[..., 0], delta[..., 1])
        np.fill_diagonal(distance, np.inf)
        overlap = np.clip(wanted - distance, 0, None)
        if overlap.max() < 0.05:
            break
        push = delta / np.maximum(distance, 1e-6)[..., None] * overlap[..., None]
        moved += 0.25 * push.sum(axis=1)
    return moved


def without_islets(geometry, smallest):
    """Drop the parts of a country that would only be specks on the map."""
    parts = [part for part in getattr(geometry, "geoms", [geometry])
             if part.geom_type == "Polygon" and part.area >= smallest]
    return MultiPolygon(parts)


def draw_static(locations, filename, area):
    """Draw one of the static maps; area is europe, germany or nogermany."""
    style = STATIC_MAPS[area]
    points = gpd.GeoDataFrame(
        locations, geometry=gpd.points_from_xy(locations.lon, locations.lat),
        crs=LONLAT).to_crs(EUROPE)
    land = gpd.read_file(STATES if area == "germany" else COUNTRIES).to_crs(EUROPE)
    if area == "germany":
        land = land[land.CNTR_CODE == "DE"]
        points = points[points.country == "DE"]
    elif area == "nogermany":
        points = points[points.country != "DE"]
    points = points[points.country.isin(set(land.CNTR_CODE) - NOT_ON_STATIC_MAPS)]
    # neighbours keep their shared borders when simplified as a coverage
    land = land.assign(geometry=land.simplify_coverage(style["detail"]))
    if area != "germany":
        # crop, so that e.g. overseas territories do not blow up the map
        west, south, east, north = points.total_bounds
        land = gpd.clip(land, box(west - PADDING, south - PADDING,
                                  east + PADDING, north + PADDING))
    land = land.assign(geometry=[without_islets(g, 15 * style["detail"] ** 2)
                                 for g in land.geometry])
    land = land[~land.is_empty]

    west, south, east, north = land.total_bounds
    west -= style["margin"] * (east - west)
    width = style["width"] / 25.4  # inches
    fig = plt.figure(figsize=(width, width * (north - south) / (east - west)))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    left_out = land.CNTR_CODE.eq("DE") & (area == "nogermany")
    colors = land.CNTR_CODE.isin(points.country).map({True: LAND_COLOR, False: OTHER_LAND_COLOR})
    land[~left_out].plot(ax=ax, color=colors[~left_out], edgecolor="white", linewidth=0.6)
    if left_out.any():  # outline only: neither sea nor a country without entries
        land[left_out].plot(ax=ax, facecolor="white", edgecolor=LAND_COLOR, linewidth=0.8)
        middle = land[left_out].geometry.iloc[0].representative_point()
        ax.annotate("Germany\nnot shown", (middle.x, middle.y), ha="center", va="center",
                    color="#666666", fontproperties=FontProperties(fname=FONT), fontsize=6.5)
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)

    # large markers first, so that they do not cover the small ones
    points = points.sort_values("num_users", ascending=False, kind="stable")
    diameters = style["marker"] * np.sqrt(points.num_users.to_numpy())
    metres_per_point = (east - west) / (width * 72)
    positions = np.column_stack([points.geometry.x, points.geometry.y])
    positions = metres_per_point * spread(
        positions / metres_per_point, diameters / 2, style["gap"])
    font = FontProperties(fname=FONT)
    for point, diameter, (x, y) in zip(points.itertuples(), diameters, positions):
        color, marker = STAGES[point.stage]
        # same area for all shapes: matplotlib takes the side of D and s, squared
        size = diameter ** 2 * (1 if marker == "o" else math.pi / 4)
        ax.scatter(x, y, s=size, c=color, marker=marker, edgecolors="white",
                   linewidths=0.5, zorder=3)
        if point.num_users > 1:
            ax.annotate(str(point.num_users), (x, y), ha="center", va="center_baseline",
                        xytext=(0, 0.1 * style["number"]), textcoords="offset points",
                        color="white", fontproperties=font, fontsize=style["number"],
                        zorder=4)

    totals = points.groupby("stage").num_users.sum()
    handles = [Line2D([], [], linestyle="", marker=marker, color=color, markeredgewidth=0,
                      markersize=6.5 if marker == "o" else 5.6,
                      label=f"{stage} ({totals[stage]})")
               for stage, (color, marker) in STAGES.items() if stage in totals]
    legend_font = font.copy()
    legend_font.set_size(FONT_SIZE)
    ax.legend(handles=handles, prop=legend_font, labelcolor="#222222", loc="upper left",
              borderaxespad=0, borderpad=0.2, handletextpad=0.2, labelspacing=0.35,
              frameon=False)
    fig.savefig(ROOT / filename, metadata={"Date": None})
    plt.close(fig)


def draw_interactive(locations, filename):
    """Assemble the Leaflet map, a single file, from the parts in templates."""
    entries = [{"name": e.common_name, "stage": e.stage, "count": e.num_users,
                "country": e.country, "lat": round(e.lat, 4), "lon": round(e.lon, 4)}
               for e in locations.itertuples()]
    stages = {stage: {"color": color, "shape": marker}
              for stage, (color, marker) in STAGES.items()
              if stage not in HIDDEN_STAGES}
    environment = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True,
                              undefined=StrictUndefined, keep_trailing_newline=True)
    environment.policies["json.dumps_kwargs"] = {"ensure_ascii": False}
    html = environment.get_template("map.html.j2").render(
        # our own files, to be included as they are
        css=Markup((TEMPLATES / "map.css").read_text("utf-8")),
        js=Markup((TEMPLATES / "map.js").read_text("utf-8")),
        data={"locations": entries, "stages": stages})
    (ROOT / filename).write_text(html, encoding="utf-8")


MAPS = {
    "europe": "europe.svg",
    "germany": "germany.svg",
    "nogermany": "restofeur.svg",
    "interactive": "map.html",
}


def main():
    parser = argparse.ArgumentParser(description="Draw maps of Chemotion ELN instances.")
    parser.add_argument("maps", nargs="*", metavar="map",
                        help=f"one or more of: {', '.join(MAPS)} (default: all)")
    chosen = parser.parse_args().maps or list(MAPS)
    if wrong := set(chosen) - MAPS.keys():
        parser.error(f"unknown map: {', '.join(sorted(wrong))}")

    plt.rcParams["svg.hashsalt"] = "elnmap"  # same input, same file
    locations = place(read_locations())
    for name in chosen:
        if name == "interactive":
            draw_interactive(locations, MAPS[name])
        else:
            draw_static(locations, MAPS[name], name)
        print(f"wrote {MAPS[name]}")


if __name__ == "__main__":
    main()
