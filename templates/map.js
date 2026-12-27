// written by generate_map.py
const { locations, stages } = JSON.parse(document.getElementById("map-data").textContent);

const views = {
    Germany: [[47.2, 5.8], [55.1, 15.1]],
    Europe: [[37, -9.5], [60.5, 27]],
    World: L.latLngBounds(locations.map(l => [l.lat, l.lon]))
};
const smallScreen = window.matchMedia("(max-width: 600px)").matches;
const stillness = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const countryNames = new Intl.DisplayNames(["en"], { type: "region" });
const isoCodes = { UK: "GB", EL: "GR" }; // where NUTS differs from ISO
for (const l of locations) {
    l.country = countryNames.of(isoCodes[l.country] || l.country);
    l.label = l.name === l.country ? l.name : `${l.name}, ${l.country}`;
    l.radius = 7 * Math.sqrt(l.count); // the area grows with the number
}

// the shapes are those of the static maps, all with the same area
function symbol(stage, radius, number) {
    const { color, shape } = stages[stage];
    const half = radius * Math.sqrt(Math.PI) / 2;
    const drawn = shape === "o"
        ? `<circle r="${radius}"/>`
        : `<rect x="${-half}" y="${-half}" width="${2 * half}" height="${2 * half}"${shape === "D" ? ' transform="rotate(45)"' : ""}/>`;
    const text = number > 1
        ? `<text text-anchor="middle" dy="0.36em" fill="#fff" font-size="12" font-weight="700">${number}</text>` : "";
    return `<svg width="${2 * radius}" height="${2 * radius}" viewBox="${-radius} ${-radius} ${2 * radius} ${2 * radius}" aria-hidden="true"><g fill="${color}" stroke="#fff" stroke-width="1.5">${drawn}</g>${text}</svg>`;
}

const map = L.map("map", { zoomControl: false, minZoom: 2, maxZoom: 12, worldCopyJump: true });
L.control.zoom({ position: "topright" }).addTo(map);
L.control.scale({ position: "bottomright", imperial: false }).addTo(map);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    className: "tiles",
    maxZoom: 12
}).addTo(map);

const layers = {};
for (const stage in stages) layers[stage] = L.layerGroup().addTo(map);
for (const l of locations) {
    const text = document.createElement("div");
    const name = document.createElement("b");
    name.textContent = l.label;
    text.append(name, document.createElement("br"), `${l.stage}: ${l.count}`);
    l.marker = L.marker([l.lat, l.lon], {
        icon: L.divIcon({
            className: "marker",
            html: symbol(l.stage, l.radius, l.count),
            iconSize: [2 * l.radius, 2 * l.radius]
        }),
        zIndexOffset: -1000 * l.count // small markers on top
    }).bindTooltip(text, { offset: [l.radius, 0] }).addTo(layers[l.stage]);
    // for screen readers, and for touch screens, which can not hover
    l.marker.on("add", () => l.marker.getElement().setAttribute("aria-label", `${l.label}, ${l.stage}: ${l.count}`));
    l.marker.on("click", () => l.marker.openTooltip());
}

// Move markers that would hide each other apart. When zoomed out, a pixel is many
// kilometres: draw them smaller, and rather let them overlap than move them too far.
const farthest = 12; // pixels
function spread() {
    const zoom = map.getZoom();
    const scale = Math.min(1, Math.max(0.4, 0.55 + 0.15 * (zoom - 3)));
    map.getContainer().style.setProperty("--marker-scale", scale);
    map.getContainer().classList.toggle("tiny-markers", scale < 0.65);
    const shown = locations.filter(l => map.hasLayer(layers[l.stage]));
    const origins = shown.map(l => map.project([l.lat, l.lon], zoom));
    const points = origins.map(p => p.clone());
    for (let round = 0, moved = true; moved && round < 200; round++) {
        moved = false;
        for (let i = 0; i < points.length; i++) {
            for (let j = 0; j < i; j++) {
                const dx = points[i].x - points[j].x, dy = points[i].y - points[j].y;
                const distance = Math.hypot(dx, dy) || 0.01;
                const overlap = scale * (shown[i].radius + shown[j].radius) - 1 - distance;
                if (overlap < 0.2) continue;
                const push = 0.3 * overlap / distance;
                points[i].x += dx * push; points[i].y += dy * push;
                points[j].x -= dx * push; points[j].y -= dy * push;
                moved = true;
            }
        }
        points.forEach((p, i) => {
            const dx = p.x - origins[i].x, dy = p.y - origins[i].y;
            const excess = Math.hypot(dx, dy) / farthest;
            if (excess > 1) {
                p.x = origins[i].x + dx / excess;
                p.y = origins[i].y + dy / excess;
            }
        });
    }
    shown.forEach((l, i) => l.marker.setLatLng(map.unproject(points[i], zoom)));
}
map.on("zoomend", spread);

function element(tag, parent, text = "") {
    const created = L.DomUtil.create(tag, "", parent);
    created.textContent = text;
    return created;
}

const panel = L.control({ position: "topleft" });
panel.onAdd = () => {
    const div = L.DomUtil.create("div", "panel");
    L.DomEvent.disableClickPropagation(div);
    L.DomEvent.disableScrollPropagation(div);
    element("h1", div).innerHTML = '<a href="https://chemotion.net/">Chemotion</a> ELN around the world';

    for (const stage in stages) {
        const total = locations.filter(l => l.stage === stage).reduce((sum, l) => sum + l.count, 0);
        if (!total) continue;
        const label = element("label", div);
        const box = element("input", label);
        box.type = "checkbox";
        box.checked = true;
        box.onchange = () => {
            box.checked ? layers[stage].addTo(map) : layers[stage].remove();
            spread();
            list();
        };
        label.insertAdjacentHTML("beforeend", symbol(stage, 8));
        element("span", label, stage);
        element("b", label, total);
    }

    const buttons = L.DomUtil.create("div", "views", div);
    for (const name in views) {
        const button = element("button", buttons, name);
        button.type = "button";
        button.onclick = () => show(name);
    }

    const details = element("details", div);
    const summary = element("summary", details);
    const search = element("input", details);
    search.type = "search";
    search.placeholder = "City or country";
    search.setAttribute("aria-label", "Search for a city or country");
    const places = L.DomUtil.create("ul", "places", details);

    // ignore case and accents: "zurich" finds "Zürich"
    const plain = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    const sorted = [...locations].sort((a, b) => a.name.localeCompare(b.name, "en"));
    function list() {
        const found = sorted.filter(l => map.hasLayer(layers[l.stage]) && plain(l.label).includes(plain(search.value.trim())));
        summary.textContent = `List of places (${found.length})`;
        places.replaceChildren();
        if (!found.length) element("li", places, "No place found.");
        for (const l of found) {
            const button = element("button", element("li", places));
            button.type = "button";
            button.innerHTML = symbol(l.stage, 6);
            const name = element("span", button, l.name + " ");
            element("small", name, l.country);
            element("b", button, l.count);
            button.setAttribute("aria-label", `${l.label}, ${l.stage}: ${l.count}`);
            button.onclick = () => {
                if (smallScreen) details.open = false;
                map.once("moveend", () => l.marker.openTooltip());
                map.setView([l.lat, l.lon], 8, { animate: !stillness });
            };
        }
    }
    search.oninput = list;
    list();
    return div;
};
panel.addTo(map);

// keep the places clear of the panel
function show(name) {
    const { offsetWidth, offsetHeight } = panel.getContainer();
    map.fitBounds(views[name], {
        paddingTopLeft: smallScreen ? [15, offsetHeight + 20] : [offsetWidth + 20, 15],
        paddingBottomRight: [15, 25],
        animate: !stillness
    });
}
show("Europe");
