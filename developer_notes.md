# Developer Notes

## What is it?

- The repository is useful for creating _static_ and _dynamic_ maps with pins. Each pin has a quanitity and tag associated with it. The tag also determines the color of the pin e.g. [here](https://map.chemotion.scc.kit.edu/) the tags are 'Production', 'Trial' etc and the quantity is visible by hovering over the pins.
- The repository consists primarily of a single python script called [`generate_map.py`](generate_map.py). Without arguments it produces all maps. To produce only some of them, name them as arguments:

  | Argument      | File            | Content                                           |
  | ------------- | --------------- | ------------------------------------------------- |
  | `europe`      | `europe.svg`    | static map of Europe                              |
  | `germany`     | `germany.svg`   | static map of Germany, with its states            |
  | `nogermany`   | `restofeur.svg` | static map of Europe without Germany              |
  | `interactive` | `map.html`      | dynamic map of the world                          |

- The workflow is supported by data in the [`data`](data) folder.
- The workflow is automated for GitHub actions using [`map_workflow`](.github/workflows/map_workflow.yml) file. The maps are generated for every push to `main` and every pull request, and can be downloaded from the page of the workflow run. Pushing a tag also publishes them as a release.
- [Dependabot](.github/dependabot.yml) proposes updates of the actions and Python packages once a month. The version of Python has to be updated by hand, see [Upgrading](#upgrading).

## How it works?

- The static map is generated using the [`geopandas`](https://geopandas.org/) library and its ability to draw maps from topological (.geojson) files. These topological files are downloaded from [Eurostat](https://ec.europa.eu/eurostat/web/gisco/) and the [GitHub repository](https://github.com/nvkelso/natural-earth-vector) of [Natural Earth](https://www.naturalearthdata.com).
- The dynamic version relies on the [Leaflet](https://leafletjs.com) JS library. It is assembled from the parts in [templates](templates): [map.html.j2](templates/map.html.j2) is a [Jinja](https://jinja.palletsprojects.com) template, into which Python inserts [map.css](templates/map.css), [map.js](templates/map.js) and, as a block of JSON, the entries and the color and shape of each stage. The stylesheet and the script are ordinary files without placeholders. The result is a single file.

### Installing Prerequistes

The Python version is set in [`.tool-versions`](.tool-versions), which is read by [asdf](https://asdf-vm.com) and by the GitHub workflow. The packages are pinned in [requirements.txt](requirements.txt). The font and topography files are downloaded by [download_prerequistes.sh](download_prerequistes.sh).

```bash
asdf plugin add python
asdf install
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
sh download_prerequistes.sh
python generate_map.py
```

### Upgrading

Set the new version with `asdf set python <version>`, recreate `.venv`, then run `pip install --upgrade .`, `pip uninstall eln_map` and `pip freeze > requirements.txt`. Free-threaded builds of Python (versions ending in `t`) can not be used as long as `pyogrio`, a dependency of `geopandas`, has no wheels for them.

## What can you adjust?

### Add / Remove entries on the Map

This can be done by adding JSON entries to the [data/plotted_locations.json](data/plotted_locations.json) file. Each entry must have the following keys:

```json
  {
    "common_name": "Zürich",
    "id_name": "Zürich",
    "stage": "Production",
    "num_users": 2,
    "country_code": "CH"
  }
```

where `common_name` is the name of the city/region (in language of your choice), `id_name` is the standard name of the city/region (in Europe) according to the NUTS standard or, for places outside Europe, the `ls_name` as used by Natural Earth geojson (most likely the common English name), `stage` is one of the keys of `STAGES` in the script, `num_users` is the number of installations in that location -- which then appears on the map -- and `country_code` is the [two letter country code as defined by ISO](https://en.wikipedia.org/wiki/ISO_3166-1_alpha-2); for the United Kingdom and Greece, the codes used by NUTS (`UK` and `EL`) work as well.

Entries that share an `id_name` are drawn side by side.

### Changing appearence

The settings are at the top of [`generate_map.py`](generate_map.py):

- `STAGES` has the color and marker of each stage, in the order used by the legend.
- `HIDDEN_STAGES` has the stages that are kept in the list of locations, but not shown on any map.
- `LAND_COLOR` and `OTHER_LAND_COLOR` are the colors of countries with and without entries.
- `STATIC_MAPS` and `FONT_SIZE` set the sizes on the static maps. These maps are drawn at the size at which they are used on slides and posters, about half a postcard, so that sizes in points are the ones that the reader gets to see. `PADDING` is the space around the outermost markers.
- `FAN_OUT` is the distance between entries that share an `id_name`.

The panel, the views (Germany, Europe, World) and the marker size of the dynamic map can be changed in [map.js](templates/map.js), its looks in [map.css](templates/map.css).

### Things to remember

- On the static maps, markers that would cover each other are moved apart, so their position is approximate.
- The static maps are cropped to the area around the European entries. Countries with entries are drawn darker than the others. Entries in Turkey (`NOT_ON_STATIC_MAPS`) only appear on the dynamic map, because they would stretch the static ones.
- The exact location of a pin is set to be the centroid of the polygon that determines its borders (as defined by NUTS level 3). In rare cases this might [actually be outside the polygon](https://support.esri.com/en/technical-article/000017716). The code will have to be adapted for the same. PR is welcome, though most algorithms that fix can be slow.
