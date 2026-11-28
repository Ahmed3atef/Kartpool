// Home page: the user's zone, the stores inside it, and open requests nearby.
// Loaded only by index.html. Server data comes from the #page-config JSON.

(function () {
    'use strict';

    const config = JSON.parse(document.getElementById('page-config').textContent);
    const csrfToken = document.querySelector('input[name="csrfmiddlewaretoken"]').value;

    const DEFAULT_CENTER = { lat: 30.0444, lng: 31.2357 }; // Cairo
    const DEFAULT_RADIUS_KM = 3;
    const RETRY_DELAY_MS = 4000;     // between retries while the server wakes up
    const MAX_WAIT_MS = 3 * 60000;   // then give up and offer a manual retry
    const OSM_POLL_MS = 5000;        // re-check while shops are imported from OpenStreetMap
    const OSM_MAX_POLLS = 36;        // ~3 minutes

    // ---------- Map ----------
    // The map needs a view before any layer (like the zone circle) can be measured.
    const startCenter = config.zone || DEFAULT_CENTER;
    const map = L.map('map', { zoomControl: true }).setView([startCenter.lat, startCenter.lng], 14);
    // A Referer is required by OSM's tile servers; without it they return
    // "Access blocked" tiles. The page's Referrer-Policy allows it.
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        referrerPolicy: 'strict-origin-when-cross-origin',
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);

    const storeLayer = L.layerGroup().addTo(map);
    const requestLayer = L.layerGroup().addTo(map);
    const storeMarkers = new Map();

    const zoneIcon = L.divIcon({
        className: 'kp-zone-pin',
        html: '<i class="fa fa-home" aria-hidden="true"></i>',
        iconSize: [34, 34],
        iconAnchor: [17, 17],
    });
    const storeIcon = L.divIcon({
        className: 'kp-store-pin',
        html: '<i class="fa fa-shopping-cart" aria-hidden="true"></i>',
        iconSize: [26, 26],
        iconAnchor: [13, 13],
        popupAnchor: [0, -12],
    });

    // ---------- DOM ----------
    const el = id => document.getElementById(id);
    const storeList = el('store-list');
    const requestList = el('request-list');
    const zoneStatus = el('zone-status');
    const zoneHint = el('zone-hint');
    const searchBox = el('search-box');

    // ---------- State ----------
    let zone = config.zone;            // {lat, lng, radius_km} or null when not saved yet
    let zoneMarker = null;
    let zoneCircle = null;
    let loadId = 0;                    // ignore responses superseded by newer loads
    let saveTimer = null;
    let pendingSave = Promise.resolve();   // resolves once the latest zone is saved

    // ---------- Helpers ----------
    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, ch => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
        }[ch]));
    }

    function message(target, html, extraClass = '') {
        target.innerHTML = `<div class="kp-empty ${extraClass}">${html}</div>`;
    }

    function wakingHtml(ms) {
        return `<div class="kp-spinner" aria-hidden="true"></div>
            <b>Waking up the server…</b><br>
            The app sleeps when idle. This loads by itself in a moment.
            <div class="small text-muted mt-1">${Math.round(ms / 1000)}s</div>`;
    }

    // Fetch JSON, retrying while Koyeb wakes the app or its database
    // (network errors, 502/503/504) instead of failing on the first try.
    async function getJson(url, id, target) {
        const started = Date.now();
        for (;;) {
            let response = null;
            try {
                response = await fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' });
            } catch (networkError) {
                response = null;
            }
            if (id !== loadId) return null;
            if (response && (response.status === 401 || response.status === 403 || response.redirected)) {
                window.location.href = '/accounts/login/?next=/';
                return null;
            }
            if (response && response.ok) return response.json();
            if (response && ![502, 503, 504].includes(response.status)) {
                throw new Error(`Server answered ${response.status}`);
            }
            const elapsed = Date.now() - started;
            if (elapsed > MAX_WAIT_MS) throw new Error('Server did not wake up in time');
            message(target, wakingHtml(elapsed), 'kp-waking');
            await new Promise(resolve => setTimeout(resolve, RETRY_DELAY_MS));
            if (id !== loadId) return null;
        }
    }

    function showError(target, retry) {
        message(target, 'Could not load this right now.<br>'
            + '<button type="button" class="btn btn-primary btn-sm mt-2">Try again</button>');
        target.querySelector('button').addEventListener('click', retry);
    }

    // ---------- Zone ----------
    function currentZone() {
        return zone || { ...DEFAULT_CENTER, radius_km: DEFAULT_RADIUS_KM };
    }

    function drawZone(fit = true) {
        const z = currentZone();
        const latlng = [z.lat, z.lng];
        if (!zoneMarker) {
            zoneMarker = L.marker(latlng, { icon: zoneIcon, draggable: true, zIndexOffset: 1000, keyboard: true, title: 'My zone center (drag to move)' })
                .addTo(map)
                .bindTooltip('Your zone center: drag to move', { direction: 'top', offset: [0, -14] });
            zoneMarker.on('dragend', () => {
                const p = zoneMarker.getLatLng();
                setZone({ lat: p.lat, lng: p.lng, radius_km: currentZone().radius_km });
            });
            zoneCircle = L.circle(latlng, { radius: z.radius_km * 1000, className: 'kp-zone-circle', interactive: false }).addTo(map);
        } else {
            zoneMarker.setLatLng(latlng);
            zoneCircle.setLatLng(latlng);
            zoneCircle.setRadius(z.radius_km * 1000);
        }
        zoneCircle.getElement()?.classList.toggle('kp-zone-unsaved', !zone);
        const radioBtn = el(`radius-${z.radius_km}`);
        if (radioBtn) radioBtn.checked = true;
        zoneHint.hidden = Boolean(zone);
        // No animation: a second fit while the first zoom animation runs gets
        // dropped (first visit: provisional zone, then the real location).
        if (fit) map.fitBounds(zoneCircle.getBounds(), { padding: [20, 20], animate: false });
    }

    function setZone(next, { save = true } = {}) {
        zone = {
            lat: Number(next.lat.toFixed(6)),
            lng: Number(next.lng.toFixed(6)),
            radius_km: next.radius_km,
        };
        drawZone();
        if (save) {
            // Debounced: dragging or clicking quickly saves only the final zone.
            clearTimeout(saveTimer);
            pendingSave = new Promise(resolve => {
                saveTimer = setTimeout(() => saveZone().then(resolve), 300);
            });
        }
        loadAll();
    }

    async function saveZone() {
        const started = Date.now();
        zoneStatus.textContent = 'Saving…';
        for (;;) {
            const body = new URLSearchParams({ lat: zone.lat, lng: zone.lng, radius_km: zone.radius_km });
            try {
                const response = await fetch(config.urls.saveZone, {
                    method: 'POST',
                    headers: { 'X-CSRFToken': csrfToken, Accept: 'application/json' },
                    body,
                });
                if (response.ok) {
                    zoneStatus.textContent = 'Saved ✓';
                    return true;
                }
                if (![502, 503, 504].includes(response.status)) throw new Error(`Server answered ${response.status}`);
            } catch (error) {
                console.error('Saving zone failed:', error);
            }
            if (Date.now() - started > MAX_WAIT_MS) {
                zoneStatus.textContent = 'Could not save zone';
                return false;
            }
            zoneStatus.textContent = 'Not saved yet, retrying…';
            await new Promise(resolve => setTimeout(resolve, RETRY_DELAY_MS));
        }
    }

    function locate() {
        return new Promise(resolve => {
            if (!navigator.geolocation) return resolve(null);
            navigator.geolocation.getCurrentPosition(
                pos => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
                error => { console.warn('Geolocation failed:', error); resolve(null); },
                { timeout: 10000, maximumAge: 60000 }
            );
        });
    }

    // ---------- Stores ----------
    function formatHours(store) {
        if (store.opening_hours) return escapeHtml(store.opening_hours);
        if (store.opening_hour || store.closing_hour) {
            const fmt = v => (v ? escapeHtml(v.slice(0, 5)) : '?');
            return `${fmt(store.opening_hour)} – ${fmt(store.closing_hour)}`;
        }
        return '';
    }

    function storeTypeLabel(type) {
        return escapeHtml(String(type || 'shop').replace(/_/g, ' '));
    }

    function renderStores(stores, { searchQuery = '', osm = null } = {}) {
        storeLayer.clearLayers();
        storeMarkers.clear();
        el('count-stores').textContent = stores.length;

        stores.forEach(store => {
            if (store.latitude == null || store.longitude == null) return;
            const marker = L.marker([store.latitude, store.longitude], { icon: storeIcon, title: store.name })
                .bindPopup(`<b>${escapeHtml(store.name)}</b><br>
                    <span class="text-muted">${storeTypeLabel(store.store_type)}${store.distance != null ? ` · ${escapeHtml(store.distance)} km` : ''}</span><br>
                    <a class="btn btn-sm btn-primary mt-2 text-white" href="/store/${encodeURIComponent(store.id)}">Open store</a>`);
            storeLayer.addLayer(marker);
            storeMarkers.set(store.id, marker);
        });

        if (stores.length === 0 && osm === 'syncing') {
            message(storeList, '<div class="kp-spinner" aria-hidden="true"></div><b>Loading shops for this area from OpenStreetMap…</b><br>'
                + '<span class="small">The first visit to an area can take up to a minute.</span>');
            return;
        }
        if (stores.length === 0) {
            let text = searchQuery
                ? `No stores in your zone match "<b>${escapeHtml(searchQuery)}</b>".`
                : 'No stores found in this zone. Try a bigger radius.';
            if (osm === 'error' || osm === 'backoff') {
                text += '<br><span class="small">Shop data from OpenStreetMap could not be loaded right now; try again in a few minutes.</span>';
            }
            message(storeList, text);
            return;
        }

        storeList.innerHTML = osm === 'syncing'
            ? '<div class="kp-syncing small"><span class="kp-spinner kp-spinner-sm" aria-hidden="true"></span> Loading more shops from OpenStreetMap…</div>'
            : '';
        stores.forEach(store => {
            const hours = formatHours(store);
            const rating = Math.max(0, Math.min(5, parseInt(store.rating, 10) || 0));
            const card = document.createElement('article');
            card.className = 'kp-card kp-store-card';
            card.innerHTML = `
                <div class="d-flex justify-content-between gap-2">
                    <a class="kp-card-title" href="/store/${encodeURIComponent(store.id)}">${escapeHtml(store.name)}</a>
                    <span class="kp-distance">${store.distance != null ? `${escapeHtml(store.distance)} km` : ''}</span>
                </div>
                <div class="kp-meta">
                    <span class="badge rounded-pill kp-type">${storeTypeLabel(store.store_type)}</span>
                    ${rating ? `<span class="kp-stars" aria-label="${rating} of 5 stars">${'<i class="fa fa-star"></i>'.repeat(rating)}</span>` : ''}
                </div>
                ${store.address ? `<div class="kp-sub"><i class="fa fa-map-marker" aria-hidden="true"></i> ${escapeHtml(store.address)}</div>` : ''}
                ${hours ? `<div class="kp-sub"><i class="fa fa-clock-o" aria-hidden="true"></i> ${hours}</div>` : ''}`;
            card.addEventListener('mouseenter', () => storeMarkers.get(store.id)?.openPopup());
            card.addEventListener('focusin', () => storeMarkers.get(store.id)?.openPopup());
            storeList.appendChild(card);
        });
    }

    // ---------- Requests ----------
    function renderRequests(requests) {
        requestLayer.clearLayers();
        el('count-requests').textContent = requests.length;

        if (!zone) {
            message(requestList, 'Set your zone to see what your neighbours need.');
            return;
        }
        if (requests.length === 0) {
            message(requestList, 'No open requests in your zone right now.<br><span class="small">Requests from neighbours inside your circle show up here.</span>');
            return;
        }

        requestList.innerHTML = '';
        requests.forEach(req => {
            const items = req.items.map(escapeHtml).join(', ');
            if (req.store_lat != null) {
                L.circleMarker([req.store_lat, req.store_lng], { radius: 9, className: 'kp-request-dot' })
                    .bindPopup(`<b>${escapeHtml(req.user)}</b> needs ${items}<br>from <b>${escapeHtml(req.store)}</b><br>
                        <span class="kp-karma-chip"><i class="fa fa-star"></i> ${req.karma}</span>`)
                    .addTo(requestLayer);
            }
            const card = document.createElement('article');
            card.className = 'kp-card kp-request-card';
            card.innerHTML = `
                <div class="d-flex justify-content-between gap-2">
                    <span class="kp-card-title">${escapeHtml(req.user)} needs</span>
                    <span class="kp-karma-chip" title="Karma you earn"><i class="fa fa-star" aria-hidden="true"></i> ${req.karma}</span>
                </div>
                <div class="kp-sub">${items}</div>
                <div class="kp-sub"><i class="fa fa-shopping-cart" aria-hidden="true"></i> from ${escapeHtml(req.store)}</div>
                <div class="kp-sub"><i class="fa fa-home" aria-hidden="true"></i> deliver ~${req.distance_km} km from your zone center</div>
                <form method="post" action="/requests/${encodeURIComponent(req.id)}/accept/" class="mt-2">
                    <input type="hidden" name="csrfmiddlewaretoken" value="${escapeHtml(csrfToken)}">
                    <button type="submit" class="btn btn-sm btn-warning">I'll deliver it</button>
                </form>`;
            requestList.appendChild(card);
        });
    }

    // ---------- Loading ----------
    async function loadStores(id, searchQuery, poll = 0) {
        const z = currentZone();
        const params = new URLSearchParams({ lat: z.lat, lng: z.lng, radius_km: z.radius_km });
        let url = config.urls.stores;
        if (searchQuery) {
            params.set('q', searchQuery);
            url = config.urls.search;
        }
        if (poll === 0) {
            message(storeList, `<div class="kp-spinner" aria-hidden="true"></div>${searchQuery ? 'Searching…' : 'Looking for shops in your zone…'}`);
        }
        try {
            const data = await getJson(`${url}?${params}`, id, storeList);
            if (!data) return;
            const syncing = data.osm === 'syncing' && poll < OSM_MAX_POLLS;
            renderStores(data.stores, { searchQuery, osm: syncing ? 'syncing' : data.osm });
            if (syncing) {
                // Shops are being imported in the background: ask again shortly.
                setTimeout(() => { if (id === loadId) loadStores(id, searchQuery, poll + 1); }, OSM_POLL_MS);
            }
        } catch (error) {
            if (id !== loadId) return;
            console.error('Loading stores failed:', error);
            showError(storeList, loadAll);
        }
    }

    async function loadRequests(id) {
        if (!zone) {
            renderRequests([]);
            return;
        }
        try {
            // The server filters by the *saved* zone, so wait for a pending save.
            message(requestList, '<div class="kp-spinner" aria-hidden="true"></div>Loading requests…');
            await pendingSave;
            if (id !== loadId) return;
            const data = await getJson(config.urls.requests, id, requestList);
            if (data) renderRequests(data.requests);
        } catch (error) {
            if (id !== loadId) return;
            console.error('Loading requests failed:', error);
            showError(requestList, loadAll);
        }
    }

    function loadAll() {
        const id = ++loadId;
        loadStores(id, searchBox.value.trim());
        loadRequests(id);
    }

    // ---------- Events ----------
    document.querySelectorAll('input[name="zone-radius"]').forEach(input => {
        input.addEventListener('change', () => {
            const z = currentZone();
            setZone({ lat: z.lat, lng: z.lng, radius_km: Number(input.value) });
        });
    });

    map.on('click', e => setZone({ lat: e.latlng.lat, lng: e.latlng.lng, radius_km: currentZone().radius_km }));

    el('use-location').addEventListener('click', async () => {
        zoneStatus.textContent = 'Locating…';
        const pos = await locate();
        if (pos) {
            setZone({ ...pos, radius_km: currentZone().radius_km });
        } else {
            zoneStatus.textContent = 'Location unavailable';
        }
    });

    el('search-form').addEventListener('submit', event => {
        event.preventDefault();
        bootstrap.Tab.getOrCreateInstance(el('tab-stores')).show();
        const id = ++loadId;
        loadStores(id, searchBox.value.trim());
        loadRequests(id);
    });
    searchBox.addEventListener('search', () => { if (!searchBox.value) loadAll(); });

    // ---------- Start ----------
    async function init() {
        if (zone) {
            drawZone();
            loadAll();
            return;
        }
        // First visit: show a provisional zone right away, then try the
        // browser location and save that as the user's zone.
        drawZone();
        message(storeList, '<div class="kp-spinner" aria-hidden="true"></div>Finding your location…');
        renderRequests([]);
        const pos = await locate();
        if (pos) {
            setZone({ ...pos, radius_km: DEFAULT_RADIUS_KM });
        } else {
            loadAll(); // show stores around the default center; zone stays unsaved
        }
    }

    init();
})();
