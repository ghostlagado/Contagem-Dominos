window.App = (() => {
	'use strict';

	const engine = window.DominosTheme;
	const THEME_KEY = 'dominos-theme';
	const THEMES = engine
		? Object.fromEntries(Object.entries(engine.THEMES).map(([key, meta]) => [key, {
			label: meta.label,
			hint: meta.hint,
			color: meta.color.light,
		}]))
		: {
			blue: { label: "Domino's Blue", color: '#006491' },
			red: { label: "Domino's Red", color: '#c8102e' },
			gradient: { label: "Domino's Gradient", color: '#006491' },
			christmas: { label: "Natal Domino's", color: '#0f6b3f' },
			dark: { label: "Domino's Dark", color: '#0f1419' },
		};
	const STATUS = {
		waste: {
			label: 'Desperdicio excessivo',
			icon: 'bi-exclamation-octagon-fill',
			badge: 'badge-soft-danger',
			row: 'row-waste',
		},
		above_expected: {
			label: 'Acima do esperado',
			icon: 'bi-arrow-up-right-circle-fill',
			badge: 'badge-soft-warning',
			row: '',
		},
		surplus: {
			label: 'Sobra excessiva',
			icon: 'bi-arrow-up-circle-fill',
			badge: 'badge-soft-warning',
			row: 'row-surplus',
		},
		below_expected: {
			label: 'Abaixo do esperado',
			icon: 'bi-arrow-down-right-circle-fill',
			badge: 'badge-soft-success',
			row: '',
		},
		normal: {
			label: 'Normal',
			icon: 'bi-check-circle-fill',
			badge: 'badge-soft-success',
			row: '',
		},
		no_orders: {
			label: 'Sem pedidos',
			icon: 'bi-bag-x',
			badge: 'badge-soft-secondary',
			row: '',
		},
		missing_reference: {
			label: 'Sem referencia',
			icon: 'bi-slash-circle',
			badge: 'badge-soft-secondary',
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
		legacy: {
			label: 'Historico legado',
			icon: 'bi-archive',
			badge: 'badge-soft-secondary',
			row: '',
		},
	};

	/* ---------- Temas e modo claro/escuro ---------- */

	function normalizeTheme(theme) {
		if (engine) {
			return engine.normalizeTheme(theme);
		}
		return theme === 'light' ? 'blue' : (THEMES[theme] ? theme : 'blue');
	}

	function preferredTheme() {
		return engine ? engine.preferredTheme() : 'blue';
	}

	function currentTheme() {
		return engine
			? engine.currentTheme()
			: normalizeTheme(document.documentElement.getAttribute('data-theme'));
	}

	function preferredMode() {
		return engine ? engine.preferredMode() : 'light';
	}

	function currentMode() {
		return engine
			? engine.currentMode()
			: (document.documentElement.getAttribute('data-mode') === 'dark' ? 'dark' : 'light');
	}

	function applyTheme(theme, persist = true) {
		if (engine) {
			return engine.applyTheme(theme, persist);
		}
		const value = normalizeTheme(theme);
		document.documentElement.setAttribute('data-theme', value);
		try {
			if (persist) {
				localStorage.setItem(THEME_KEY, value);
			}
		} catch (error) {
			/* armazenamento indisponivel */
		}
		return value;
	}

	function applyMode(mode, persist = true) {
		if (engine) {
			return engine.applyMode(mode, persist);
		}
		const value = mode === 'dark' ? 'dark' : 'light';
		document.documentElement.setAttribute('data-mode', value);
		document.documentElement.setAttribute('data-bs-theme', value);
		return value;
	}

	function particlesEnabled() {
		return engine ? engine.particlesEnabled() : true;
	}

	function setParticlesEnabled(enabled, persist = true) {
		return engine ? engine.setParticlesEnabled(enabled, persist) : Boolean(enabled);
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

	function csrfToken() {
		const meta = document.querySelector('meta[name="csrf-token"]');
		return meta ? meta.getAttribute('content') || '' : '';
	}

	function redirectToLogin() {
		const path = `${window.location.pathname}${window.location.search}`;
		if (window.location.pathname.startsWith('/auth/') || window.location.pathname === '/login') {
			return;
		}
		window.location.assign(`/auth/login?next=${encodeURIComponent(path)}`);
	}

	async function api(url, { method = 'GET', body = null, redirectOnAuth = true } = {}) {
		const options = { method, headers: {}, credentials: 'same-origin' };
		const token = csrfToken();
		if (token) {
			options.headers['X-CSRF-Token'] = token;
		}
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
			if (redirectOnAuth && (response.status === 401 || (data && data.status === 'PasswordChangeRequired'))) {
				redirectToLogin();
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
		return `${number.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}%`;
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
		const withPct = ['waste', 'surplus', 'above_expected', 'below_expected', 'normal'];
		const pct = variation && withPct.includes(status)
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

	/* ---------- Tempo real autenticado ---------- */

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
			withCredentials: true,
		});
		live.socket = socket;

		socket.on('connect', () => {
			live.connected = true;
			live.setStatus('online');
			socket.emit('session:check');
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

		socket.on('connect_error', (error) => {
			live.setStatus(navigator.onLine === false ? 'offline' : 'connecting');
			if (error && String(error.message || '').includes('unauthorized')) {
				redirectToLogin();
			}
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

		// Heartbeat leve: encerra a sessao do usuario quando expira ou e revogada.
		window.setInterval(() => {
			if (socket.connected) {
				socket.emit('session:check');
			}
		}, 60000);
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
		if (engine) {
			engine.init();
		} else {
			applyTheme(preferredTheme(), false);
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
		applyMode,
		applyTheme,
		capitalize,
		csrfToken,
		currentMode,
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
		particlesEnabled,
		preferredMode,
		preferredTheme,
		redirectToLogin,
		rowClass,
		setParticlesEnabled,
		statusMeta,
		stepFor,
		toast,
		variationBadge,
	};
})();
