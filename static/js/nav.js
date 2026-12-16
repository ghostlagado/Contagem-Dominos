/* Navegacao compartilhada: menu secundario em tres pontos (desktop e dock mobile). */
(function () {
	'use strict';

	function closeAll(except) {
		document.querySelectorAll('.nav-more.is-open, .dock-more.is-open').forEach((menu) => {
			if (menu !== except) {
				menu.classList.remove('is-open');
				const trigger = menu.querySelector('[data-more-trigger]');
				const panel = menu.querySelector('[data-more-panel]');
				if (trigger) {
					trigger.setAttribute('aria-expanded', 'false');
				}
				if (panel) {
					panel.hidden = true;
				}
			}
		});
	}

	function toggle(menu) {
		const willOpen = !menu.classList.contains('is-open');
		closeAll(menu);
		menu.classList.toggle('is-open', willOpen);
		const trigger = menu.querySelector('[data-more-trigger]');
		const panel = menu.querySelector('[data-more-panel]');
		if (trigger) {
			trigger.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
		}
		if (panel) {
			panel.hidden = !willOpen;
		}
	}

	document.addEventListener('DOMContentLoaded', () => {
		document.querySelectorAll('.nav-more, .dock-more').forEach((menu) => {
			const trigger = menu.querySelector('[data-more-trigger]');
			const panel = menu.querySelector('[data-more-panel]');
			if (!trigger || !panel) {
				return;
			}
			trigger.addEventListener('click', (event) => {
				event.preventDefault();
				event.stopPropagation();
				toggle(menu);
			});
			panel.addEventListener('click', (event) => {
				if (event.target.closest('a, button[type="submit"]')) {
					closeAll();
				}
			});
		});

		document.addEventListener('click', (event) => {
			if (!event.target.closest('.nav-more, .dock-more')) {
				closeAll();
			}
		});

		document.addEventListener('keydown', (event) => {
			if (event.key === 'Escape') {
				closeAll();
			}
		});
	});
})();
