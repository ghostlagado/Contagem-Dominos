/*
 * Motor central de temas, modos claro/escuro e efeitos visuais.
 * Cada identidade visual tem suas proprias particulas, geradas por um unico sistema reutilizavel.
 */
(function () {
	'use strict';

	const THEME_KEY = 'dominos-theme';
	const MODE_KEY = 'dominos-mode';
	const PARTICLES_KEY = 'dominos-particles';

	const THEMES = {
		blue: {
			label: "Domino's Blue",
			hint: 'Azul predominante com destaque vermelho.',
			color: { light: '#006491', dark: '#0b4d6e' },
		},
		red: {
			label: "Domino's Red",
			hint: 'Vermelho predominante com apoio azul.',
			color: { light: '#c8102e', dark: '#7d1424' },
		},
		gradient: {
			label: "Domino's Gradient",
			hint: 'Gradiente azul e vermelho em elementos-chave.',
			color: { light: '#006491', dark: '#123447' },
		},
		christmas: {
			label: "Natal Domino's",
			hint: 'Vermelho e verde em equilibrio, com neve discreta.',
			color: { light: '#146c43', dark: '#0d2f23' },
		},
		dark: {
			label: "Domino's Dark",
			hint: 'Superficies escuras com destaques da marca.',
			color: { light: '#27333f', dark: '#0f1419' },
		},
	};

	const MODES = {
		light: { label: 'Claro' },
		dark: { label: 'Escuro' },
	};

	// Perfis de particulas: baixa densidade, animacao leve e cores adaptadas ao modo.
	const PARTICLE_PROFILES = {
		blue: {
			kind: 'tech',
			count: 14,
			symbol: '',
			colors: {
				light: ['rgba(0, 100, 145, 0.42)', 'rgba(40, 140, 186, 0.32)', 'rgba(0, 78, 115, 0.26)'],
				dark: ['rgba(87, 194, 240, 0.38)', 'rgba(140, 214, 247, 0.28)', 'rgba(47, 159, 206, 0.34)'],
			},
		},
		red: {
			kind: 'float',
			count: 13,
			symbol: '',
			colors: {
				light: ['rgba(200, 16, 46, 0.30)', 'rgba(227, 24, 55, 0.22)', 'rgba(183, 18, 43, 0.26)'],
				dark: ['rgba(255, 96, 118, 0.30)', 'rgba(227, 24, 55, 0.32)', 'rgba(255, 143, 159, 0.22)'],
			},
		},
		gradient: {
			kind: 'drift',
			count: 16,
			symbol: '',
			colors: {
				light: ['rgba(0, 100, 145, 0.32)', 'rgba(183, 18, 43, 0.28)', 'rgba(11, 91, 131, 0.26)', 'rgba(227, 24, 55, 0.24)'],
				dark: ['rgba(87, 194, 240, 0.30)', 'rgba(255, 96, 118, 0.28)', 'rgba(140, 214, 247, 0.24)', 'rgba(227, 24, 55, 0.32)'],
			},
		},
		dark: {
			kind: 'glow',
			count: 18,
			symbol: '',
			colors: {
				light: ['rgba(39, 51, 63, 0.22)', 'rgba(0, 100, 145, 0.24)', 'rgba(200, 16, 46, 0.18)'],
				dark: ['rgba(104, 190, 232, 0.34)', 'rgba(255, 255, 255, 0.22)', 'rgba(227, 24, 55, 0.26)'],
			},
		},
		christmas: {
			kind: 'snow',
			count: 22,
			symbol: '\u2744',
			colors: {
				light: ['rgba(176, 42, 55, 0.42)', 'rgba(20, 108, 67, 0.36)', 'rgba(255, 255, 255, 0.95)'],
				dark: ['rgba(255, 255, 255, 0.82)', 'rgba(191, 232, 211, 0.62)', 'rgba(255, 176, 187, 0.42)'],
			},
		},
	};

	const listeners = new Set();
	let initialized = false;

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

	function normalizeTheme(value) {
		if (value === 'light') {
			return 'blue';
		}
		return THEMES[value] ? value : 'blue';
	}

	function normalizeMode(value) {
		return value === 'dark' ? 'dark' : 'light';
	}

	function prefersReducedMotion() {
		return Boolean(
			window.matchMedia
			&& window.matchMedia('(prefers-reduced-motion: reduce)').matches
		);
	}

	function storedPreferences() {
		const rawTheme = storageGet(THEME_KEY);
		const rawMode = storageGet(MODE_KEY);
		let theme = 'blue';
		let mode = null;
		if (rawTheme === 'light') {
			theme = 'blue';
			mode = mode || 'light';
		} else if (rawTheme === 'dark') {
			theme = 'dark';
			mode = mode || 'dark';
		} else if (THEMES[rawTheme]) {
			theme = rawTheme;
		}
		if (rawMode === 'light' || rawMode === 'dark') {
			mode = rawMode;
		}
		if (!mode) {
			mode = prefersReducedMotion() ? 'light' : (
				window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
					? 'dark'
					: 'light'
			);
		}
		return { theme: normalizeTheme(theme), mode: normalizeMode(mode) };
	}

	function currentTheme() {
		return normalizeTheme(document.documentElement.getAttribute('data-theme'));
	}

	function currentMode() {
		return normalizeMode(document.documentElement.getAttribute('data-mode'));
	}

	function preferredTheme() {
		return storedPreferences().theme;
	}

	function preferredMode() {
		return storedPreferences().mode;
	}

	function particlesEnabled() {
		const stored = storageGet(PARTICLES_KEY);
		if (stored === 'off' || stored === 'false') {
			return false;
		}
		if (stored === 'on' || stored === 'true') {
			return true;
		}
		return document.documentElement.getAttribute('data-particles') !== 'off';
	}

	function clearParticles(container) {
		container.replaceChildren();
		container.classList.remove('is-active');
		container.dataset.particleKind = '';
	}

	function buildParticles(theme, mode, enabled) {
		const container = document.getElementById('theme-particles');
		if (!container) {
			return;
		}
		if (!enabled || prefersReducedMotion()) {
			clearParticles(container);
			container.classList.toggle('is-disabled', !enabled);
			return;
		}
		container.classList.remove('is-disabled');
		const profile = PARTICLE_PROFILES[theme] || PARTICLE_PROFILES.blue;
		const palette = profile.colors[mode] || profile.colors.light;
		const signature = `${theme}:${mode}`;
		if (container.classList.contains('is-active') && container.dataset.particleSignature === signature) {
			return;
		}

		const fragment = document.createDocumentFragment();
		for (let index = 0; index < profile.count; index += 1) {
			const particle = document.createElement('span');
			const sizeBase = profile.kind === 'snow' ? 7 : 4;
			const sizeRange = profile.kind === 'snow' ? 9 : 5;
			const size = sizeBase + (index % 4) * (sizeRange / 3);
			const left = ((index * 97 + 13) % 100);
			const delay = ((index * 1.73) % 16).toFixed(2);
			const duration = (
				profile.kind === 'snow' ? 16 : (profile.kind === 'glow' ? 13 : 18)
			) + (index % 5) * 2.7;
			const drift = ((index % 2 === 0 ? 1 : -1) * (10 + (index % 4) * 8)).toFixed(0);
			particle.className = `theme-particle particle--${profile.kind}`;
			if (profile.kind === 'snow' && index % 3 === 0) {
				particle.textContent = profile.symbol;
				particle.classList.add('is-flake');
				particle.style.fontSize = `${size + 3}px`;
			}
			particle.style.left = `${left}%`;
			particle.style.width = `${size}px`;
			particle.style.height = `${size}px`;
			particle.style.animationDelay = `-${delay}s`;
			particle.style.animationDuration = `${duration.toFixed(2)}s`;
			particle.style.setProperty('--particle-color', palette[index % palette.length]);
			particle.style.setProperty('--particle-drift', `${drift}px`);
			particle.style.setProperty('--particle-alpha', (0.46 + (index % 3) * 0.16).toFixed(2));
			particle.style.setProperty('--particle-delay', `${delay}m`);
			fragment.appendChild(particle);
		}
		container.replaceChildren(fragment);
		container.dataset.particleSignature = signature;
		container.dataset.particleKind = profile.kind;
		container.classList.add('is-active');
	}

	function syncThemeParticles(theme, mode) {
		buildParticles(
			normalizeTheme(theme || currentTheme()),
			normalizeMode(mode || currentMode()),
			particlesEnabled()
		);
	}

	function updateMetaColor(theme, mode) {
		const meta = THEMES[theme] || THEMES.blue;
		const themeColor = document.querySelector('meta[name="theme-color"]');
		if (themeColor) {
			themeColor.setAttribute('content', meta.color[mode] || meta.color.light);
		}
	}

	function notify() {
		const detail = {
			theme: currentTheme(),
			mode: currentMode(),
			particles: particlesEnabled(),
		};
		listeners.forEach((handler) => {
			try {
				handler(detail);
			} catch (error) {
				console.error(error);
			}
		});
		try {
			window.dispatchEvent(new CustomEvent('dominos:theme-change', { detail }));
		} catch (error) {
			/* navegadores antigos sem CustomEvent */
		}
	}

	function apply(theme, mode, { persist = true, silent = false } = {}) {
		const nextTheme = normalizeTheme(theme || currentTheme());
		const nextMode = normalizeMode(mode || currentMode());
		const root = document.documentElement;
		root.setAttribute('data-theme', nextTheme);
		root.setAttribute('data-mode', nextMode);
		root.setAttribute('data-bs-theme', nextMode);
		updateMetaColor(nextTheme, nextMode);
		buildParticles(nextTheme, nextMode, particlesEnabled());
		if (persist) {
			storageSet(THEME_KEY, nextTheme);
			storageSet(MODE_KEY, nextMode);
		}
		if (!silent) {
			notify();
		}
		return { theme: nextTheme, mode: nextMode };
	}

	function applyTheme(theme, persist = true) {
		return apply(theme, currentMode(), { persist }).theme;
	}

	function applyMode(mode, persist = true) {
		return apply(currentTheme(), mode, { persist }).mode;
	}

	function setParticlesEnabled(enabled, persist = true) {
		const value = Boolean(enabled);
		document.documentElement.setAttribute('data-particles', value ? 'on' : 'off');
		if (persist) {
			storageSet(PARTICLES_KEY, value ? 'on' : 'off');
		}
		syncThemeParticles();
		if (persist) {
			notify();
		}
		return value;
	}

	function init() {
		if (initialized) {
			return;
		}
		initialized = true;
		const prefs = storedPreferences();
		document.documentElement.setAttribute(
			'data-particles',
			particlesEnabled() ? 'on' : 'off'
		);
		apply(prefs.theme, prefs.mode, { persist: false, silent: true });
		const media = window.matchMedia
			? window.matchMedia('(prefers-reduced-motion: reduce)')
			: null;
		if (media) {
			const onChange = () => syncThemeParticles();
			if (media.addEventListener) {
				media.addEventListener('change', onChange);
			} else if (media.addListener) {
				media.addListener(onChange);
			}
		}
	}

	window.DominosTheme = {
		THEMES,
		MODES,
		apply,
		applyMode,
		applyTheme,
		currentMode,
		currentTheme,
		init,
		normalizeMode,
		normalizeTheme,
		onChange(handler) {
			listeners.add(handler);
			return () => listeners.delete(handler);
		},
		particlesEnabled,
		preferredMode,
		preferredTheme,
		prefersReducedMotion,
		setParticlesEnabled,
		syncParticles: syncThemeParticles,
	};

	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', init);
	} else {
		init();
	}
})();
