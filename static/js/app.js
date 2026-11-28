// Home page map + store list. Loaded only by index.html.

const DEFAULT_LOCATION = { lat: 30.033333, lng: 31.233334 }; // Cairo, where the demo stores are
const RETRY_DELAY_MS = 4000;     // wait between retries while the server wakes up
const MAX_WAIT_MS = 3 * 60000;   // give up (and offer a manual retry) after 3 minutes

const map = L.map('map').setView([DEFAULT_LOCATION.lat, DEFAULT_LOCATION.lng], 13);

// OpenStreetMap tiles. The tile servers require a Referer header: the old
// "{s}.tile.openstreetmap.org" subdomains are deprecated, and a missing Referer
// is what caused the "Access blocked" tiles.
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).addTo(map);

const storeList = document.getElementById('store-list');
let markers = [];
let userMarker = null;
let userCircle = null;
let lastPosition = null;
let requestId = 0; // ignore responses from requests that were superseded by a newer one

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

function formatHour(value) {
    return value ? escapeHtml(value.slice(0, 5)) : '—';
}

function clearMarkers() {
    markers.forEach(marker => map.removeLayer(marker));
    markers = [];
}

function addStoreMarkers(stores) {
    clearMarkers();
    stores.forEach(store => {
        if (store.latitude == null || store.longitude == null) return;
        const distance = store.distance != null ? `<br>Distance: ${escapeHtml(store.distance)} km` : '';
        const marker = L.marker([store.latitude, store.longitude])
            .addTo(map)
            .bindPopup(`<b><a href="/store/${encodeURIComponent(store.id)}">${escapeHtml(store.name)}</a></b>`
                + `<br>Type: ${escapeHtml(store.store_type)}<br>Address: ${escapeHtml(store.address)}${distance}`);
        markers.push(marker);
    });
}

function showUserLocation(lat, lng) {
    if (userMarker) map.removeLayer(userMarker);
    if (userCircle) map.removeLayer(userCircle);
    userMarker = L.marker([lat, lng]).addTo(map).bindPopup('You are here!');
    userCircle = L.circle([lat, lng], { color: 'blue', radius: 15 }).addTo(map);
    map.setView([lat, lng], 13);
}

function showMessage(html, className = 'store-message') {
    storeList.innerHTML = `<div class="${className}">${html}</div>`;
}

function updateStoreList(stores, searchQuery) {
    if (stores.length === 0) {
        showMessage(searchQuery
            ? `No stores match "<b>${escapeHtml(searchQuery)}</b>".`
            : 'No stores within 5 km of you. Try searching for a store name or type.');
        return;
    }

    storeList.innerHTML = '';
    stores.forEach(store => {
        const rating = Math.max(0, Math.min(5, parseInt(store.rating, 10) || 0));
        const stars = '<span class="fa fa-star checked"></span>'.repeat(rating);
        const distance = store.distance != null ? `${escapeHtml(store.distance)} km` : '—';

        const storeItem = document.createElement('div');
        storeItem.className = 'store-item';
        storeItem.innerHTML = `
            <a href="/store/${encodeURIComponent(store.id)}"><b>${escapeHtml(store.name)}</b></a><br>
            Type: ${escapeHtml(store.store_type)}<br>
            Distance: ${distance}<br>
            Opening: ${formatHour(store.opening_hour)}<br>
            Closing: ${formatHour(store.closing_hour)}<br>
            Rating: ${stars || '—'}`;
        storeList.appendChild(storeItem);
    });
}

function showWaking(elapsedMs) {
    const seconds = Math.round(elapsedMs / 1000);
    showMessage(`
        <div class="waking-spinner" aria-hidden="true"></div>
        <b>Waking up the server…</b><br>
        The app sleeps when idle. Stores will load by themselves in a moment.
        <div class="waking-time">${seconds}s</div>`, 'store-message waking');
}

function showLoadError(retry) {
    showMessage('Could not load stores right now. <br><button type="button" class="btn btn-primary btn-sm mt-2">Try again</button>');
    storeList.querySelector('button').addEventListener('click', retry);
}

// Fetch JSON, retrying while Koyeb is still waking up the app or its database
// (network errors, 502/503/504) instead of failing on the first attempt.
async function fetchWithWakeup(url, id) {
    const started = Date.now();
    for (;;) {
        let response = null;
        try {
            response = await fetch(url, { headers: { 'Accept': 'application/json' }, cache: 'no-store' });
        } catch (networkError) {
            response = null; // instance not reachable yet
        }

        if (id !== requestId) return null; // a newer search replaced this one
        if (response && response.ok) return response.json();
        if (response && response.status === 403) {
            window.location.href = '/accounts/login/?next=/'; // session expired
            return null;
        }
        if (response && ![502, 503, 504].includes(response.status)) {
            throw new Error(`Server answered ${response.status}`);
        }

        const elapsed = Date.now() - started;
        if (elapsed > MAX_WAIT_MS) throw new Error('Server did not wake up in time');
        showWaking(elapsed);
        await new Promise(resolve => setTimeout(resolve, RETRY_DELAY_MS));
        if (id !== requestId) return null;
    }
}

async function loadStores(position, searchQuery = '') {
    const id = ++requestId;
    const params = new URLSearchParams({ lat: position.lat, lng: position.lng });
    let apiUrl = '/api/stores/';
    if (searchQuery) {
        params.set('q', searchQuery);
        apiUrl = '/api/stores_search/';
    }

    showMessage('Loading stores…');
    try {
        const stores = await fetchWithWakeup(`${apiUrl}?${params}`, id);
        if (stores === null) return;
        addStoreMarkers(stores);
        updateStoreList(stores, searchQuery);
    } catch (error) {
        if (id !== requestId) return;
        console.error('Error fetching stores:', error);
        showLoadError(() => loadStores(position, searchQuery));
    }
}

function locate() {
    return new Promise(resolve => {
        if (!navigator.geolocation) {
            resolve(null);
            return;
        }
        navigator.geolocation.getCurrentPosition(
            pos => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
            error => {
                console.warn('Error getting location:', error);
                resolve(null);
            },
            { timeout: 10000, maximumAge: 60000 }
        );
    });
}

async function init() {
    showMessage('Finding your location…');
    const position = await locate();
    if (position) {
        lastPosition = position;
        showUserLocation(position.lat, position.lng);
    } else {
        // Location denied or unavailable: still show the stores, around Cairo.
        lastPosition = DEFAULT_LOCATION;
        const notice = document.getElementById('location-notice');
        if (notice) notice.hidden = false;
    }
    loadStores(lastPosition);
}

document.getElementById('search-form').addEventListener('submit', event => {
    event.preventDefault();
    const searchQuery = document.getElementById('search-box').value.trim();
    // An empty search goes back to the "nearby stores" list.
    loadStores(lastPosition || DEFAULT_LOCATION, searchQuery);
});

init();
