(() => {
	'use strict';

	const state = {
		cutoff: '',
	};

	const saveButton = document.getElementById('save-settings');
	const cutoffInput = document.getElementById('cutoff');
	const themeOptions = document.getElementById('theme-options');
	const modeOptions = document.getElementById('mode-options');
	const particlesToggle = document.getElementById('particles-toggle');

	document.addEventListener('DOMContentLoaded', () => {
		saveButton.addEventListener('click', save);
		initTheme();
		initMode();
		initParticles();
		if (window.DominosTheme) {
			DominosTheme.onChange(() => {
				syncThemeSelection(App.currentTheme());
				syncModeSelection(App.currentMode());
				if (particlesToggle) {
					particlesToggle.checked = App.particlesEnabled();
				}
			});
		}
		load();
	});

	/* Modo claro/escuro independente do tema escolhido. */
	function initMode() {
		if (!modeOptions) {
			return;
		}
		const current = App.currentMode();
		modeOptions.querySelectorAll('input[name="mode"]').forEach((input) => {
			input.checked = input.value === current;
			input.addEventListener('change', () => {
				if (!input.checked) {
					return;
				}
				App.applyMode(input.value);
				syncModeSelection(App.currentMode());
				App.toast('Modo de exibicao aplicado.', 'success', 2000);
			});
		});
		syncModeSelection(current);
	}

	function syncModeSelection(value) {
		if (!modeOptions) {
			return;
		}
		modeOptions.querySelectorAll('.mode-option').forEach((option) => {
			const selected = option.dataset.modeValue === value;
			option.classList.toggle('is-selected', selected);
			const input = option.querySelector('input');
			if (input) {
				input.checked = selected;
			}
		});
	}

	/* Ativa/desativa particulas sem afetar tema ou modo. */
	function initParticles() {
		if (!particlesToggle) {
			return;
		}
		particlesToggle.checked = App.particlesEnabled();
		particlesToggle.addEventListener('change', () => {
			App.setParticlesEnabled(particlesToggle.checked);
			App.toast(
				particlesToggle.checked ? 'Efeitos visuais ativados.' : 'Efeitos visuais desativados.',
				'success',
				2000
			);
		});
	}

	/* Sincroniza os radios com o tema ativo e aplica a escolha na hora. */
	function initTheme() {
		if (!themeOptions) {
			return;
		}
		const current = App.currentTheme();
		themeOptions.querySelectorAll('input[name="theme"]').forEach((input) => {
			input.checked = input.value === current;
			input.addEventListener('change', () => {
				if (!input.checked) {
					return;
				}
				const value = App.applyTheme(input.value);
				syncThemeSelection(value);
				App.toast('Tema aplicado.', 'success', 2000);
			});
		});
		syncThemeSelection(current);
	}

	function syncThemeSelection(value) {
		if (!themeOptions) {
			return;
		}
		themeOptions.querySelectorAll('.theme-option').forEach((option) => {
			const selected = option.dataset.themeValue === value;
			option.classList.toggle('is-selected', selected);
			const input = option.querySelector('input');
			if (input) {
				input.checked = selected;
			}
		});
	}

	async function load() {
		const result = await App.api('/settings');
		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel carregar as configuracoes.', 'danger');
			return;
		}
		state.cutoff = result.data.cutoff || '';
		if (cutoffInput) {
			cutoffInput.value = state.cutoff;
		}
	}

	async function save() {
		if (saveButton) {
			saveButton.disabled = true;
			saveButton.querySelector('.spinner-border').classList.remove('d-none');
		}

		const result = await App.api('/settings', {
			method: 'POST',
			body: {
				cutoff: cutoffInput ? cutoffInput.value.trim() : '',
			},
		});

		if (saveButton) {
			saveButton.disabled = false;
			saveButton.querySelector('.spinner-border').classList.add('d-none');
		}

		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel salvar as configuracoes.', 'danger');
			return;
		}

		state.cutoff = result.data.cutoff || '';
		if (cutoffInput) {
			cutoffInput.value = state.cutoff;
		}
		App.toast('Configuracoes salvas.', 'success');
	}
})();
