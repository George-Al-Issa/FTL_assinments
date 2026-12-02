import { api } from "./common.js";

const mapElement = document.querySelector("#drought-map");
const loadButton = document.querySelector("#drought-load");
const refreshButton = document.querySelector("#drought-refresh");
const status = document.querySelector("#drought-status");
const metrics = document.querySelector("#drought-metrics");

if (mapElement && window.L) {
    let map = null;
    let markers = null;
    let loaded = false;
    let loading = false;

    const colors = {
        "No Drought": "#2e8b57",
        "Moderate Drought": "#f1c40f",
        "Severe Drought": "#e67e22",
        "Extreme Drought": "#c0392b"
    };

    function initializeMap() {
        if (map) return;

        map = L.map("drought-map").setView([35, 38.5], 6);

        L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors"
        }).addTo(map);

        markers = L.featureGroup().addTo(map);
    }

    function renderMetrics(result) {
        const counts = {};

        for (const item of result.predictions) {
            counts[item.drought_class] =
                (counts[item.drought_class] ?? 0) + 1;
        }

        metrics.replaceChildren();

        const summary = [
            ["Locations", result.locations_count],
            ["No Drought", counts["No Drought"] ?? 0],
            ["Moderate", counts["Moderate Drought"] ?? 0],
            ["Severe", counts["Severe Drought"] ?? 0],
            ["Extreme", counts["Extreme Drought"] ?? 0],
            ["Macro F1", Number(result.macro_f1).toFixed(3)]
        ];

        for (const [label, value] of summary) {
            const card = document.createElement("div");
            card.className = "panel";

            const heading = document.createElement("strong");
            heading.textContent = label;

            const number = document.createElement("p");
            number.textContent = String(value);

            card.append(heading, number);
            metrics.append(card);
        }
    }

    function renderMap(result) {
        markers.clearLayers();

        for (const item of result.predictions) {
            const color = colors[item.drought_class] ?? "#777777";

            const marker = L.circleMarker(
                [item.latitude, item.longitude],
                {
                    radius: 7,
                    color: "#ffffff",
                    weight: 1.5,
                    fillColor: color,
                    fillOpacity: 0.95
                }
            );

            const popup = document.createElement("div");

            const title = document.createElement("strong");
            title.textContent = item.drought_class;

            const coordinates = document.createElement("p");
            coordinates.textContent =
                "Latitude: " + item.latitude +
                ", Longitude: " + item.longitude;

            const dates = document.createElement("p");
            dates.textContent =
                "Input: " + item.input_date +
                " | Forecast: " + item.forecast_date;

            popup.append(title, coordinates, dates);
            marker.bindPopup(popup);
            marker.addTo(markers);
        }

        if (markers.getLayers().length) {
            map.fitBounds(markers.getBounds(), {
                padding: [20, 20],
                maxZoom: 7
            });
        }
    }

    async function loadForecast(forceRefresh = false) {
        if (loading) return;

        loading = true;
        loadButton.disabled = true;
        refreshButton.disabled = true;

        status.textContent =
            "Loading national drought forecast...";

        try {
            initializeMap();

            const endpoint = forceRefresh
                ? "/v1/admin/drought/forecast?force_refresh=true"
                : "/v1/admin/drought/forecast";

            const result = await api(endpoint);
            if (!result.predictions || !result.predictions.length) {
                throw new Error("The API returned no drought predictions.");
            }

            renderMap(result);
            renderMetrics(result);

            status.textContent =
                "Forecast loaded. Input: " + result.input_date +
                ". Forecast date: " + result.forecast_date +
                ". Locations: " + result.locations_count +
                ". Status: " + result.status;

            loaded = true;

            requestAnimationFrame(() => map.invalidateSize());

        } catch (error) {
            status.textContent =
                "Could not load forecast: " + error.message;

        } finally {
            loading = false;
            loadButton.disabled = false;
            refreshButton.disabled = false;
        }
    }

    loadButton.addEventListener("click", () => loadForecast(false));

    refreshButton.addEventListener("click", () => loadForecast(true));

    document.addEventListener("crosafe:view", event => {
        if (event.detail === "drought") {
            initializeMap();

            requestAnimationFrame(() => {
                map.invalidateSize();

                if (!loaded) loadForecast(false);
            });
        }
    });

    const legend = document.querySelector("#drought-legend");

    if (legend) {
        legend.replaceChildren();

        for (const [name, color] of Object.entries(colors)) {
            const item = document.createElement("p");
            const dot = document.createElement("span");

            dot.style.cssText =
                "display:inline-block;width:12px;height:12px;" +
                "border-radius:50%;background:" + color +
                ";margin-right:8px";

            item.append(dot, document.createTextNode(name));
            legend.append(item);
        }
    }

} else if (mapElement) {
    status.textContent = "Leaflet map library is unavailable.";
}
