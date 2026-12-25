// WASH GIS PRO - map, dashboard, filters and registration form

const STATUS_COLORS = {
    "Functional": "#2e7d32",
    "Minor Issue": "#f9a825",
    "Non-functional": "#c62828"
};

// Fill colour = facility type, border colour = status
const TYPE_COLORS = {
    "DTW": "#1565c0",
    "STW": "#00bcd4",
    "Latrine": "#8d5524",
    "BC": "#8e24aa"
};

const FILTERS = {
    filterType: "facility_type",
    filterCamp: "camp",
    filterBlock: "block",
    filterSubBlock: "sub_block",
    filterStatus: "functionality"
};

const byId = id => document.getElementById(id);

// Map starts at the camp area
const map = L.map("map").setView([21.2, 92.16], 12);

// Satellite view (default) and street view
const esri = "https://server.arcgisonline.com/ArcGIS/rest/services";
const zoom = { maxZoom: 20, maxNativeZoom: 18 };

const imagery = L.tileLayer(`${esri}/World_Imagery/MapServer/tile/{z}/{y}/{x}`,
    { ...zoom, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics" });
const labels = L.tileLayer(
    `${esri}/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}`, zoom);

const satellite = L.layerGroup([imagery, labels]).addTo(map);

const street = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    { maxZoom: 20, maxNativeZoom: 19, attribution: "&copy; OpenStreetMap contributors" });

L.control.layers({ "Satellite": satellite, "Street": street }).addTo(map);

const facilityLayer = L.layerGroup().addTo(map);
let allFacilities = [];
let editingId = null;

// Dashboard counters
function updateDashboard(list) {
    const count = (key, value) => list.filter(f => f[key] === value).length;

    byId("total").textContent = list.length;
    byId("dtw").textContent = count("facility_type", "DTW");
    byId("stw").textContent = count("facility_type", "STW");
    byId("latrine").textContent = count("facility_type", "Latrine");
    byId("bc").textContent = count("facility_type", "BC");

    byId("statusSummary").textContent = Object.keys(STATUS_COLORS)
        .map(s => `${s}: ${count("functionality", s)}`)
        .join(" | ");
}

// Popup is built with textContent so typed text cannot run as code
function popupContent(f) {
    const box = document.createElement("div");
    const rows = [
        ["ID", f.facility_id],
        ["Type", f.facility_type],
        ["Camp", f.camp],
        ["Block", f.block],
        ["Sub-block", f.sub_block],
        ["Status", f.functionality],
        ["GPS", `${f.latitude}, ${f.longitude}`],
        ["Remarks", f.remarks]
    ];

    rows.forEach(([label, value]) => {
        const line = document.createElement("div");
        line.textContent = `${label}: ${value || "-"}`;
        box.appendChild(line);
    });

    if (f.photo) {
        const img = document.createElement("img");
        img.src = `/photos/${f.photo}`;
        img.style.cssText = "display:block;width:200px;margin-top:8px";
        box.appendChild(img);
    }

    const link = document.createElement("a");
    link.href = `/records/${encodeURIComponent(f.facility_id)}`;
    link.textContent = "History / Water test";
    link.style.display = "block";
    box.appendChild(link);

    const role = document.body.dataset.role;
    [["Edit", startEdit], ["Delete", deleteFacility]]
        .filter(([text]) => role === "admin" || (role === "field" && text === "Edit"))
        .forEach(([text, action]) => {
        const button = document.createElement("button");
        button.textContent = text;
        button.style.cssText = "margin:8px 8px 0 0;padding:5px 12px";
        button.addEventListener("click", () => action(f));
        box.appendChild(button);
    });

    return box;
}

function drawMarkers(list, fit) {
    facilityLayer.clearLayers();
    const points = [];

    list.forEach(f => {
        const point = [Number(f.latitude), Number(f.longitude)];
        points.push(point);

        L.circleMarker(point, {
            radius: 8,
            color: STATUS_COLORS[f.functionality] || "#616161",
            weight: 4,
            fillColor: TYPE_COLORS[f.facility_type] || "#616161",
            fillOpacity: 1
        })
            .bindPopup(popupContent(f))
            .bindTooltip(f.facility_type === "Latrine" ? "LT" : f.facility_type, {
                permanent: true,
                direction: "right",
                offset: [8, 0]
            })
            .addTo(facilityLayer);
    });

    if (fit && points.length) {
        map.fitBounds(points, { padding: [30, 30], maxZoom: 17 });
    }
}

// Each dropdown only offers values that match the dropdowns before it
function fillFilterOptions() {
    let list = allFacilities;

    Object.entries(FILTERS).forEach(([id, key]) => {
        const select = byId(id);
        const current = select.value;
        const values = [...new Set(list.map(f => f[key]).filter(Boolean))].sort();

        select.replaceChildren(new Option("All", ""));
        values.forEach(v => select.add(new Option(v === "Latrine" ? "LT" : v, v)));
        select.value = values.includes(current) ? current : "";

        if (select.value) {
            list = list.filter(f => f[key] === select.value);
        }
    });
}

function applyFilters(fit = true) {
    fillFilterOptions();

    const list = allFacilities.filter(f =>
        Object.entries(FILTERS).every(([id, key]) => {
            const value = byId(id).value;
            return !value || f[key] === value;
        })
    );

    updateDashboard(list);
    drawMarkers(list, fit);
}

function showMessage(text, ok) {
    const message = byId("formMessage");
    message.textContent = text;
    message.style.color = ok ? "#2e7d32" : "#c62828";
}

async function loadFacilities() {
    try {
        const response = await fetch("/api/facilities");
        if (!response.ok) throw new Error(`HTTP ${response.status}`);

        allFacilities = await response.json();
        applyFilters();
    } catch (err) {
        console.error(err);
        showMessage("Could not load facilities", false);
    }
}

byId("facilityForm").addEventListener("submit", async event => {
    event.preventDefault();

    const fields = [
        "facility_id", "facility_type", "camp", "block", "sub_block",
        "functionality", "latitude", "longitude", "remarks"
    ];
    const data = Object.fromEntries(
        fields.map(id => [id, byId(id).value.trim()])
    );

    const button = byId("saveFacilityBtn");
    button.disabled = true;

    try {
        const url = editingId
            ? `/api/facilities/${encodeURIComponent(editingId)}`
            : "/api/facilities";
        const response = await fetch(url, {
            method: editingId ? "PUT" : "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data)
        });
        const result = await response.json();

        showMessage(result.message, response.ok);

        if (response.ok) {
            const file = byId("photo").files[0];
            if (file) {
                const form = new FormData();
                form.append("photo", file);
                const up = await fetch(`/api/photo/${encodeURIComponent(data.facility_id)}`,
                    { method: "POST", body: form });
                if (!up.ok) showMessage("Facility saved, photo upload failed", false);
            }
            warnDistance(data);

            byId("facilityForm").reset();
            // Clear filters so the new facility is visible
            Object.keys(FILTERS).forEach(id => (byId(id).value = ""));
            await loadFacilities();
        }
    } catch (err) {
        console.error(err);
        showMessage("Could not save facility", false);
    } finally {
        button.disabled = false;
    }
});

Object.keys(FILTERS).forEach(id =>
    byId(id).addEventListener("change", () => applyFilters())
);

// Edit and delete
function startEdit(f) {
    byId("facilityForm").reset();
    ["facility_id", "facility_type", "camp", "block", "sub_block",
     "functionality", "latitude", "longitude", "remarks"]
        .forEach(id => (byId(id).value = f[id] ?? ""));

    editingId = f.facility_id;
    byId("saveFacilityBtn").textContent = "Update Facility";
    byId("cancelEditBtn").hidden = false;
    byId("facilityForm").scrollIntoView({ behavior: "smooth" });
}

async function deleteFacility(f) {
    if (!confirm(`Delete ${f.facility_id}?`)) return;

    try {
        const response = await fetch(
            `/api/facilities/${encodeURIComponent(f.facility_id)}`,
            { method: "DELETE" }
        );
        const result = await response.json();
        byId("facilityForm").reset();
        showMessage(result.message, response.ok);
        await loadFacilities();
    } catch (err) {
        console.error(err);
        showMessage("Could not delete facility", false);
    }
}

byId("facilityForm").addEventListener("reset", () => {
    editingId = null;
    byId("saveFacilityBtn").textContent = "Save Facility";
    byId("cancelEditBtn").hidden = true;
});

// Excel export of the filtered list
byId("exportBtn").addEventListener("click", () => {
    const params = new URLSearchParams();

    Object.entries(FILTERS).forEach(([id, key]) => {
        if (byId(id).value) params.set(key, byId(id).value);
    });

    window.location.href = `/export/excel?${params}`;
});

// Warn when a latrine and a tube well are closer than 30 m
function warnDistance(d) {
    const wells = ["DTW", "STW"];
    const near = allFacilities.filter(f =>
        (d.facility_type === "Latrine" ? wells.includes(f.facility_type)
            : wells.includes(d.facility_type) && f.facility_type === "Latrine") &&
        map.distance([d.latitude, d.longitude], [f.latitude, f.longitude]) < 30);
    if (near.length) {
        alert(`Warning: within 30 m of ${near.map(f => f.facility_id).join(", ")}`);
    }
}

byId("gpsBtn").addEventListener("click", () => {
    if (!navigator.geolocation) return showMessage("GPS not supported", false);
    navigator.geolocation.getCurrentPosition(
        p => {
            byId("latitude").value = p.coords.latitude.toFixed(6);
            byId("longitude").value = p.coords.longitude.toFixed(6);
            showMessage(`GPS accuracy: ${Math.round(p.coords.accuracy)} m`, true);
        },
        () => showMessage("Could not get location", false),
        { enableHighAccuracy: true, timeout: 15000 });
});

byId("searchBtn").addEventListener("click", () => {
    const text = byId("search").value.trim().toLowerCase();
    const f = allFacilities.find(x => x.facility_id.toLowerCase() === text);
    if (!f) return alert("Not found");
    map.setView([f.latitude, f.longitude], 18);
    L.popup().setLatLng([f.latitude, f.longitude])
        .setContent(popupContent(f)).openOn(map);
});

// Camp boundary, shown only if static/boundary.geojson exists
fetch("/static/boundary.geojson")
    .then(r => r.ok ? r.json() : null)
    .then(g => g && L.geoJSON(g, { style: { color: "#ffeb3b", fill: false } }).addTo(map));

// Legend: filled dot = type, ring = status
const dot = (style, text) => `<span><i style="display:inline-block;width:12px;height:12px;
    border-radius:50%;margin-right:5px;${style}"></i>${text}</span>`;
document.querySelector(".legend").innerHTML =
    Object.entries(TYPE_COLORS).map(([t, c]) => dot(`background:${c}`, t)).join("") +
    Object.entries(STATUS_COLORS).map(([t, c]) => dot(`border:3px solid ${c}`, t)).join("");

loadFacilities();
