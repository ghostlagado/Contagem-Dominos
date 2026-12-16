/* Tela de login: estado de carregamento sem expor se o usuario existe. */
(function () {
	'use strict';

	document.addEventListener('DOMContentLoaded', () => {
		const form = document.getElementById('login-form');
		if (!form) {
			return;
		}
		const button = form.querySelector('button[type="submit"]');
		const spinner = form.querySelector('.login-spinner');
		const label = form.querySelector('.login-submit-label');
		form.addEventListener('submit', () => {
			if (!form.checkValidity()) {
				return;
			}
			if (button) {
				button.disabled = true;
			}
			if (spinner) {
				spinner.classList.remove('d-none');
			}
			if (label) {
				label.textContent = 'Entrando...';
			}
		});
		if ('serviceWorker' in navigator && window.isSecureContext) {
			navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {
				/* PWA opcional: o login continua funcionando online */
			});
		}
	});
})();
