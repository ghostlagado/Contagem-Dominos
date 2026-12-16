/*
 * Aplica tema, modo claro/escuro e preferencia de particulas antes da primeira pintura.
 * Migra os valores antigos "light"/"dark" gravados em dominos-theme.
 */
(function () {
	'use strict';
	var THEMES = ['blue', 'red', 'gradient', 'christmas', 'dark'];
	var theme = 'blue';
	var mode = 'light';
	var particles = true;
	try {
		var storedTheme = localStorage.getItem('dominos-theme');
		var storedMode = localStorage.getItem('dominos-mode');
		if (storedTheme === 'light') {
			theme = 'blue';
			if (!storedMode) {
				mode = 'light';
			}
		} else if (storedTheme === 'dark') {
			theme = 'dark';
			if (!storedMode) {
				mode = 'dark';
			}
		} else if (THEMES.indexOf(storedTheme) >= 0) {
			theme = storedTheme;
		}
		if (storedMode === 'light' || storedMode === 'dark') {
			mode = storedMode;
		} else {
			mode = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
		}
		var storedParticles = localStorage.getItem('dominos-particles');
		if (storedParticles === 'off' || storedParticles === 'false') {
			particles = false;
		}
	} catch (error) {
		theme = 'blue';
		mode = 'light';
	}
	var root = document.documentElement;
	root.setAttribute('data-theme', theme);
	root.setAttribute('data-mode', mode);
	root.setAttribute('data-bs-theme', mode);
	root.setAttribute('data-particles', particles ? 'on' : 'off');
})();
