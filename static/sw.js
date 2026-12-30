/* Service worker: cache apenas de assets estaticos. Dados de contagem nunca sao servidos do cache. */
const CACHE_NAME = 'dominos-static-v9';
const OFFLINE_URL = '/offline';
const PRECACHE = [
	'/offline',
	'/manifest.json',
	'/static/css/app.css',
	'/static/js/theme-boot.js',
	'/static/js/theme.js',
	'/static/js/common.js',
	'/static/js/nav.js',
	'/static/js/login.js',
	'/static/js/offline.js',
	'/static/js/change_password.js',
	'/static/js/users.js',
	'/static/js/count.js',
	'/static/js/calc.js',
	'/static/js/history.js',
	'/static/js/reports.js',
	'/static/js/products.js',
	'/static/js/settings.js',
	'/static/js/stock.js',
	'/static/js/dashboard.js',
	'/static/vendor/socket.io.min.js',
	'/static/img/dominos-logo.png',
	'/static/img/icon-192.png',
	'/static/img/icon-512.png',
	'/static/img/icon-maskable-512.png',
	'/static/img/apple-touch-icon.png',
	'/static/img/favicon-32.png',
	'/static/img/favicon.ico',
];

self.addEventListener('install', (event) => {
	event.waitUntil(
		caches.open(CACHE_NAME)
			.then((cache) => cache.addAll(PRECACHE))
			.then(() => self.skipWaiting())
	);
});

self.addEventListener('activate', (event) => {
	event.waitUntil(
		caches.keys()
			.then((keys) => Promise.all(
				keys
					.filter((key) => key !== CACHE_NAME)
					.map((key) => caches.delete(key))
			))
			.then(() => self.clients.claim())
	);
});

self.addEventListener('fetch', (event) => {
	const request = event.request;
	if (request.method !== 'GET') {
		return;
	}

	const url = new URL(request.url);

	if (request.mode === 'navigate') {
		event.respondWith(
			fetch(request).catch(() => caches.match(OFFLINE_URL))
		);
		return;
	}

	if (url.origin === self.location.origin) {
		if (
			url.pathname.startsWith('/static/')
			|| url.pathname === '/manifest.json'
			|| url.pathname === OFFLINE_URL
		) {
			event.respondWith(
				caches.match(request).then((cached) => {
					if (cached) {
						return cached;
					}
					return fetch(request).then((response) => {
						const copy = response.clone();
						caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
						return response;
					});
				})
			);
		}
		return;
	}

	if (url.hostname === 'cdn.jsdelivr.net') {
		event.respondWith(
			caches.match(request).then((cached) => {
				if (cached) {
					return cached;
				}
				return fetch(request).then((response) => {
					const copy = response.clone();
					caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
					return response;
				});
			})
		);
	}
});