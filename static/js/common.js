window.App = (() => {
	'use strict';

	const THEME_KEY = 'dominos-theme';
	const THEMES = {
		blue: { label: "Domino's Blue", bs: 'light', color: '#006491' },
		red: { label: "Domino's Red", bs: 'light', color: '#c8102e' },
		gradient: { label: "Domino's Gradient", bs: 'light', color: '#006491' },
		christmas: {
			label: "Natal Domino's",
			bs: 'light',
			color: '#0f6b3f',
			seasonal: true,
			particles: true,
		},
		dark: { label: "Domino's Dark", bs: 'dark', color: '#0f1419' },
	};
	const STATUS = {
		waste: {
			label: 'Desperdicio',
			icon: 'bi-exclamation-octagon-fill',
			badge: 'badge-soft-danger',
			row: 'row-waste',
		},
		surplus: {
			label: 'Sobra',
			icon: 'bi-arrow-up-circle-fill',
			badge: 'badge-soft-warning',
			row: 'row-surplus',
		},
		normal: {
			label: 'Normal',
			icon: 'bi-check-circle-fill',
			badge: 'badge-soft-success',
			row: '',
		},
		first: {
			label: '1a contagem',
			icon: 'bi-flag',
			badge: 'badge-soft-secondary',
			row: '',
		},
		pending: {
			label: 'Pendente',
			icon: 'bi-hourglass-split',
			badge: 'badge-soft-secondary',
			row: '',
		},
	};

	function storageGet(key) {
		try {
			return window.localStorage.getItem(key);
		} catch (error) {
			return null;
		}
	}

	function storageSet(key, value) {
		try {
			window.localStorage.setItem(key, value);
		} catch (error) {
			/* modo privado pode bloquear o armazenamento */
		}
	}

	/* ---------- Temas ---------- */

	/** Normaliza o tema salvo, migrando os valores antigos claro/escuro. */
	function normalizeTheme(theme) {
		if (theme === 'light') {
			return 'blue';
		}
		return THEMES[theme] ? theme : 'blue';
	}

	function preferredTheme() {
		const stored = storageGet(THEME_KEY);
		if (stored) {
			return normalizeTheme(stored);
		}
		return normalizeTheme(document.documentElement.getAttribute('data-theme'));
	}

	function currentTheme() {
		return normalizeTheme(document.documentElement.getAttribute('data-theme'));
	}

	function prefersReducedMotion() {
		return window.matchMedia
			&& window.matchMedia('(prefers-reduced-motion: reduce)').matches;
	}

	/* Particulas sazonais: poucos elementos, sem captura de ponteiro e sem animacao com movimento reduzido. */
	function syncThemeParticles(theme) {
		const container = document.getElementById('theme-particles');
		if (!container) {
			return;
		}
		const meta = THEMES[theme] || THEMES.blue;
		if (!meta.particles || prefersReducedMotion()) {
			container.innerHTML = '';
			container.classList.remove('is-active');
			return;
		}
		if (container.classList.contains('is-active')) {
			return;
		}
		const total = 18;
		const flakes = [];
		for (let index = 0; index < total; index += 1) {
			const left = Math.round((index * 100) / total + (index % 3) * 1.7);
			const size = 7 + (index % 4) * 2;
			const delay = ((index * 1.9) % 14).toFixed(2);
			const duration = (15 + (index % 5) * 3.5).toFixed(2);
			const opacity = (0.28 + (index % 3) * 0.12).toFixed(2);
			const glyph = index % 4 === 0 ? '&#10052;' : '';
			flakes.push(
				`<span class="theme-particle" style="left:${left}%;width:${size}px;height:${size}px;` +
				`animation-delay:-${delay}s;animation-duration:${duration}s;opacity:${opacity};">${glyph}</span>`
			);
		}
		container.innerHTML = flakes.join('');
		container.classList.add('is-active');
	}

	/** Aplica o tema, persiste no dispositivo e atualiza a cor da barra do navegador. */
	function applyTheme(theme, persist = true) {
		const value = normalizeTheme(theme);
		const meta = THEMES[value];
		const root = document.documentElement;
		root.setAttribute('data-theme', value);
		root.setAttribute('data-bs-theme', meta.bs);
		const themeColor = document.querySelector('meta[name="theme-color"]');
		if (themeColor) {
			themeColor.setAttribute('content', meta.color);
		}
		syncThemeParticles(value);
		if (persist) {
			storageSet(THEME_KEY, value);
		}
		return value;
	}

	function escapeHtml(value) {
		return String(value ?? '')
			.replaceAll('&', '&amp;')
			.replaceAll('<', '&lt;')
			.replaceAll('>', '&gt;')
			.replaceAll('"', '&quot;')
			.replaceAll("'", '&#039;');
	}

	function toast(message, variant = 'primary', delay = 4000) {
		const container = document.getElementById('toast-container');
		if (!container) {
			return;
		}
		const inverse = ['primary', 'danger', 'success', 'dark', 'secondary'].includes(variant);
		const element = document.createElement('div');
		element.className = `toast align-items-center text-bg-${variant} border-0`;
		element.setAttribute('role', 'status');
		element.setAttribute('aria-live', 'polite');
		element.innerHTML = `
			<div class="d-flex">
				<div class="toast-body">${escapeHtml(message)}</div>
				<button type="button" class="btn-close ${inverse ? 'btn-close-white' : ''} me-2 m-auto" data-bs-dismiss="toast" aria-label="Fechar"></button>
			</div>
		`;
		container.appendChild(element);
		const instance = new bootstrap.Toast(element, { delay });
		element.addEventListener('hidden.bs.toast', () => element.remove());
		instance.show();
	}

	async function api(url, { method = 'GET', body = null } = {}) {
		const options = { method, headers: {} };
		if (body !== null) {
			options.headers['Content-Type'] = 'application/json';
			options.body = JSON.stringify(body);
		}
		try {
			const response = await fetch(url, options);
			let data = null;
			try {
				data = await response.json();
			} catch (error) {
				data = null;
			}
			const ok = response.ok && (data === null || data.ok !== false);
			return {
				ok,
				status: response.status,
				data,
				message: (data && data.msg) || (ok ? 'Sucesso' : 'Falha na operacao'),
			};
		} catch (error) {
			return {
				ok: false,
				status: 0,
				data: null,
				message: navigator.onLine === false
					? 'Sem conexao com o servidor. Reconecte para salvar.'
					: 'Falha de conexao com o servidor.',
			};
		}
	}

	function debounce(fn, delay = 500) {
		let timer = null;
		return (...args) => {
			clearTimeout(timer);
			timer = setTimeout(() => fn(...args), delay);
		};
	}

	function fmtQty(value) {
		if (value === null || value === undefined || value === '') {
			return '\u2014';
		}
		const number = Number(value);
		if (!Number.isFinite(number)) {
			return '\u2014';
		}
		return number.toLocaleString('pt-BR', { maximumFractionDigits: 3 });
	}

	function fmtPct(value) {
		if (value === null || value === undefined) {
			return '';
		}
		const number = Number(value);
		if (!Number.isFinite(number)) {
			return '';
		}
		return `${number.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`;
	}

	function dateParts(dateStr) {
		const [year, month, day] = String(dateStr).split('-').map(Number);
		return new Date(year, (month || 1) - 1, day || 1, 12, 0, 0);
	}

	function formatLongDate(dateStr) {
		if (!dateStr) {
			return '\u2014';
		}
		return dateParts(dateStr).toLocaleDateString('pt-BR', {
			weekday: 'long',
			day: '2-digit',
			month: 'long',
			year: 'numeric',
		});
	}

	function formatShortDate(dateStr) {
		if (!dateStr) {
			return '\u2014';
		}
		return dateParts(dateStr).toLocaleDateString('pt-BR');
	}

	function formatDateTime(iso) {
		if (!iso) {
			return '\u2014';
		}
		const date = new Date(iso);
		if (Number.isNaN(date.getTime())) {
			return '\u2014';
		}
		return date.toLocaleString('pt-BR', {
			day: '2-digit',
			month: '2-digit',
			year: 'numeric',
			hour: '2-digit',
			minute: '2-digit',
		});
	}

	function cycleTypeLabel(type) {
		return type === 'weekly' ? 'Semanal' : 'Diaria';
	}

	function variationBadge(variation) {
		const status = (variation && variation.status) || 'pending';
		const meta = STATUS[status] || STATUS.pending;
		const pct = status === 'waste' || status === 'surplus'
			? fmtPct(variation.pct)
			: '';
		const suffix = pct ? ` ${pct}` : '';
		return `<span class="badge ${meta.badge}"><i class="bi ${meta.icon} me-1"></i>${meta.label}${suffix}</span>`;
	}

	function statusMeta(status) {
		return STATUS[status] || STATUS.pending;
	}

	function rowClass(status) {
		return statusMeta(status).row;
	}

	function stepFor(unit) {
		return unit === 'KG' ? '0.001' : '1';
	}

	function inputValue(value) {
		if (value === null || value === undefined) {
			return '';
		}
		return String(value);
	}

	function capitalize(text) {
		return text ? text.charAt(0).toUpperCase() + text.slice(1) : '';
	}

	/* ---------- Tempo real ---------- */

	const listeners = [];

	const live = {
		socket: null,
		connected: false,
		status: 'connecting',
		on(handler) {
			listeners.push(handler);
			return () => {
				const index = listeners.indexOf(handler);
				if (index >= 0) {
					listeners.splice(index, 1);
				}
			};
		},
		onScopes(scopes, handler) {
			const wanted = new Set(scopes);
			return this.on((payload) => {
				const received = (payload && payload.scopes) || [];
				if (received.some((scope) => wanted.has(scope))) {
					handler(payload);
				}
			});
		},
		/* O estado de conexao e interno: a interface nao exibe indicador permanente. */
		setStatus(status) {
			this.status = status;
		},
	};

	function initLive() {
		if (typeof window.io !== 'function') {
			live.setStatus('offline');
			return;
		}
		const socket = window.io({
			transports: ['websocket', 'polling'],
			reconnection: true,
			reconnectionDelay: 600,
			reconnectionDelayMax: 5000,
		});
		live.socket = socket;

		socket.on('connect', () => {
			live.connected = true;
			live.setStatus('online');
			listeners.forEach((handler) => {
				try {
					handler({ reason: 'reconnected', scopes: ['count', 'calc', 'history', 'reports', 'stock', 'dashboard'] });
				} catch (error) {
					console.error(error);
				}
			});
		});

		socket.on('disconnect', () => {
			live.connected = false;
			live.setStatus(navigator.onLine === false ? 'offline' : 'connecting');
		});

		socket.on('connect_error', () => {
			live.setStatus(navigator.onLine === false ? 'offline' : 'connecting');
		});

		socket.on('state:changed', (payload) => {
			listeners.forEach((handler) => {
				try {
					handler(payload || {});
				} catch (error) {
					console.error(error);
				}
			});
		});
	}

	function updateConnectivity() {
		const offline = navigator.onLine === false;
		const banner = document.getElementById('offline-banner');
		if (banner) {
			banner.classList.toggle('d-none', !offline);
		}
		if (offline) {
			live.setStatus('offline');
		} else if (!live.connected) {
			live.setStatus('connecting');
		}
	}

	function registerServiceWorker() {
		if (!('serviceWorker' in navigator) || !window.isSecureContext) {
			return;
		}
		navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {
			/* PWA opcional: a aplicacao continua funcionando online */
		});
	}

	document.addEventListener('DOMContentLoaded', () => {
		applyTheme(preferredTheme(), false);
		if (window.matchMedia) {
			const media = window.matchMedia('(prefers-reduced-motion: reduce)');
			const onChange = () => syncThemeParticles(currentTheme());
			if (media.addEventListener) {
				media.addEventListener('change', onChange);
			}
		}
		initLive();
		updateConnectivity();
		window.addEventListener('online', updateConnectivity);
		window.addEventListener('offline', updateConnectivity);
		registerServiceWorker();
	});

	return {
		STATUS,
		THEMES,
		api,
		applyTheme,
		capitalize,
		currentTheme,
		cycleTypeLabel,
		debounce,
		escapeHtml,
		fmtPct,
		fmtQty,
		formatDateTime,
		formatLongDate,
		formatShortDate,
		inputValue,
		live,
		preferredTheme,
		rowClass,
		statusMeta,
		stepFor,
		toast,
		variationBadge,
	};
})();