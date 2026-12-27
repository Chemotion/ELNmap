#!/bin/sh
# download the font and the geographical data into the data folder
set -eu
cd "$(dirname "$0")/data"
nuts=https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson
wget -nv -N https://github.com/googlefonts/opensans/raw/main/fonts/ttf/OpenSans-Bold.ttf
for level in 0 1 3; do
    wget -nv -N "$nuts/NUTS_RG_01M_2021_4326_LEVL_$level.geojson"
done
wget -nv -N https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_populated_places_simple.geojson
