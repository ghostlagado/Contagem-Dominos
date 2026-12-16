(() => {
	'use strict';

	const state = {
		tolerance: null,
		defaults: null,
		units: ['KG', 'UN'],
		cutoff: '',
		defaultPct: 20,
	};

	const cards = document.getElementById('settings-cards');
	const saveButton = document.getElementById('save-settings');
	const cutoffInput = document.getElementById('cutoff');
	const defaultPctInput = document.getElementById('default-pct');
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
			cards.innerHTML = `<div class="col-12"><div class="alert alert-danger">${App.escapeHtml(result.message)}</div></div>`;
			return;
		}
		state.tolerance = result.data.tolerance;
		state.defaults = result.data.defaults;
		state.units = result.data.units || ['KG', 'UN'];
		state.cutoff = result.data.cutoff || '';
		state.defaultPct = result.data.default_pct ?? 20;
		cutoffInput.value = state.cutoff;
		if (defaultPctInput) {
			defaultPctInput.value = App.inputValue(state.defaultPct);
		}
		render();
	}

	function render() {
		cards.innerHTML = state.units.map((unit) => {
			const limits = state.tolerance[unit] || {};
			const defaults = (state.defaults && state.defaults[unit]) || {};
			const description = unit === 'KG'
				? 'Produtos medidos em quilogramas.'
				: 'Produtos medidos em unidades.';
			const unitStep = unit === 'KG' ? '0.001' : '1';

			return `
				<div class="col-lg-6">
					<div class="card h-100 shadow-sm">
						<div class="card-header bg-body">
							<span class="badge unit-badge me-2">${unit}</span>
							<span class="small text-secondary">${description}</span>
						</div>
						<div class="card-body">
							<div class="row g-3">
								<div class="col-sm-6">
									<label class="form-label small" for="waste-${unit}">Desperdicio excessivo acima de (%)</label>
									<input id="waste-${unit}" class="form-control" type="number" min="0" max="1000" step="0.1" value="${App.inputValue(limits.waste_pct)}">
									<div class="form-text">Padrao: ${App.fmtPct(defaults.waste_pct)}</div>
								</div>
								<div class="col-sm-6">
									<label class="form-label small" for="surplus-${unit}">Sobra excessiva acima de (%)</label>
									<input id="surplus-${unit}" class="form-control" type="number" min="0" max="1000" step="0.1" value="${App.inputValue(limits.surplus_pct)}">
									<div class="form-text">Padrao: ${App.fmtPct(defaults.surplus_pct)}</div>
								</div>
								<div class="col-sm-6">
									<label class="form-label small" for="min-${unit}">Diferenca minima (${unit})</label>
									<input id="min-${unit}" class="form-control" type="number" min="0" step="${unitStep}" value="${App.inputValue(limits.min_diff)}">
									<div class="form-text">Variacoes ate este valor nao geram alerta.</div>
								</div>
							</div>
						</div>
					</div>
				</div>
			`;
		}).join('');
	}

	async function save() {
		const tolerance = {};
		for (const unit of state.units) {
			const waste = Number(document.getElementById(`waste-${unit}`).value);
			const surplus = Number(document.getElementById(`surplus-${unit}`).value);
			const minDiff = Number(document.getElementById(`min-${unit}`).value);

			if (![waste, surplus, minDiff].every((value) => Number.isFinite(value) && value >= 0)) {
				App.toast(`Preencha valores validos para ${unit}.`, 'warning');
				return;
			}
			tolerance[unit] = {
				waste_pct: waste,
				surplus_pct: surplus,
				min_diff: minDiff,
			};
		}

		const defaultPct = Number(defaultPctInput ? defaultPctInput.value : state.defaultPct);
		if (!Number.isFinite(defaultPct) || defaultPct < 0 || defaultPct > 1000) {
			App.toast('Informe um percentual padrao de consumo valido (0 a 1000%).', 'warning');
			return;
		}

		saveButton.disabled = true;
		saveButton.querySelector('.spinner-border').classList.remove('d-none');

		const result = await App.api('/settings', {
			method: 'POST',
			body: {
				tolerance,
				cutoff: cutoffInput.value.trim(),
				default_pct: defaultPct,
			},
		});

		saveButton.disabled = false;
		saveButton.querySelector('.spinner-border').classList.add('d-none');

		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel salvar as configuracoes.', 'danger');
			return;
		}

		state.tolerance = result.data.tolerance;
		state.cutoff = result.data.cutoff || '';
		state.defaultPct = result.data.default_pct ?? defaultPct;
		cutoffInput.value = state.cutoff;
		if (defaultPctInput) {
			defaultPctInput.value = App.inputValue(state.defaultPct);
		}
		App.toast('Configuracoes salvas.', 'success');
		render();
	}
})();
