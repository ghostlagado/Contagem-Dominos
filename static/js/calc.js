(() => {
	'use strict';

	const state = {
		products: [],
		cycle: null,
		closed: false,
		selected: null,
		activeIndex: -1,
		mode: 'set',
	};

	const calc = {
		display: '0',
		accumulator: null,
		operator: null,
		waiting: false,
		evaluated: false,
		expression: '',
		error: false,
	};

	const SYMBOLS = { sum: '+', sub: '\u2212', mlt: '\u00d7', div: '\u00f7' };

	const displayEl = document.getElementById('calc-value');
	const expressionEl = document.getElementById('calc-expression');
	const searchInput = document.getElementById('product-search');
	const menu = document.getElementById('product-menu');
	const selectedBox = document.getElementById('selected-product');
	const selectedName = document.getElementById('selected-name');
	const selectedMeta = document.getElementById('selected-meta');
	const selectedAlert = document.getElementById('selected-alert');
	const applyButton = document.getElementById('apply-product');
	const applyHint = document.getElementById('apply-hint');
	const closedNote = document.getElementById('calc-closed-note');

	document.addEventListener('DOMContentLoaded', () => {
		bindCalculator();
		bindKeyboard();
		bindCombobox();
		applyButton.addEventListener('click', applyResult);
		document.querySelectorAll('[data-apply-mode]').forEach((button) => {
			button.addEventListener('click', () => setMode(button.dataset.applyMode));
		});
		document.getElementById('clear-product').addEventListener('click', clearSelection);
		document.addEventListener('click', (event) => {
			if (!document.getElementById('product-combobox').contains(event.target)) {
				hideMenu();
			}
		});
		App.live.onScopes(['count', 'calc'], refreshProducts);
		loadProducts();
	});

	function applyData(data) {
		const selectedId = state.selected ? state.selected.id : null;
		state.products = data.products || [];
		state.cycle = data.cycle || null;
		state.closed = !state.cycle;

		if (selectedId) {
			const updated = state.products.find((item) => item.id === selectedId);
			if (updated) {
				state.selected = updated;
				updateSelectedInfo();
			} else {
				clearSelection();
			}
		}

		updateClosedNote();
		updateApplyState();
	}

	function updateClosedNote() {
		if (!state.closed) {
			closedNote.classList.add('d-none');
			return;
		}
		closedNote.innerHTML = state.products.length > 0
			? '<i class="bi bi-lock-fill me-1"></i>O dia ja foi finalizado. A calculadora continua funcionando, mas nao e possivel aplicar resultados.'
			: '<i class="bi bi-info-circle me-1"></i>Nenhuma contagem aberta. A calculadora funciona normalmente; abra uma contagem para aplicar resultados aos produtos.';
		closedNote.classList.remove('d-none');
	}

	async function loadProducts() {
		const result = await App.api('/count');
		if (!result.ok) {
			App.toast(result.message || 'Falha ao carregar os produtos.', 'danger');
			return;
		}
		applyData(result.data);
	}

	async function refreshProducts() {
		const result = await App.api('/count');
		if (!result.ok) {
			return;
		}
		applyData(result.data);
	}

	/* ---------- Calculadora ---------- */

	function bindCalculator() {
		document.querySelectorAll('[data-digit]').forEach((button) => {
			button.addEventListener('click', () => pressDigit(button.dataset.digit));
		});
		document.querySelectorAll('[data-op]').forEach((button) => {
			button.addEventListener('click', () => pressOperator(button.dataset.op));
		});
		document.querySelectorAll('[data-action]').forEach((button) => {
			button.addEventListener('click', () => {
				const action = button.dataset.action;
				if (action === 'clear') {
					resetCalculator();
				} else if (action === 'backspace') {
					pressBackspace();
				} else if (action === 'percent') {
					pressPercent();
				} else if (action === 'dot') {
					pressDot();
				} else if (action === 'equals') {
					pressEquals();
				}
			});
		});
		renderCalculator();
	}

	function bindKeyboard() {
		document.addEventListener('keydown', (event) => {
			const tag = (event.target.tagName || '').toLowerCase();
			if (tag === 'input' || tag === 'textarea' || tag === 'select') {
				return;
			}
			const key = event.key;
			if (/^[0-9]$/.test(key)) {
				event.preventDefault();
				pressDigit(key);
			} else if (key === ',' || key === '.') {
				event.preventDefault();
				pressDot();
			} else if (key === '+' || key === '-' || key === '*' || key === '/') {
				event.preventDefault();
				const map = { '+': 'sum', '-': 'sub', '*': 'mlt', '/': 'div' };
				pressOperator(map[key]);
			} else if (key === 'Enter' || key === '=') {
				event.preventDefault();
				pressEquals();
			} else if (key === 'Backspace') {
				event.preventDefault();
				pressBackspace();
			} else if (key === 'Escape') {
				resetCalculator();
			} else if (key === '%') {
				event.preventDefault();
				pressPercent();
			}
		});
	}

	function currentNumber() {
		const parsed = Number(String(calc.display).replace(',', '.'));
		return Number.isFinite(parsed) ? parsed : 0;
	}

	function formatNumber(value) {
		if (!Number.isFinite(value)) {
			return '0';
		}
		const rounded = Math.round((value + Number.EPSILON) * 1e6) / 1e6;
		return rounded.toLocaleString('pt-BR', {
			maximumFractionDigits: 6,
			useGrouping: false,
		});
	}

	function renderCalculator() {
		displayEl.textContent = calc.display;
		displayEl.classList.toggle('calc-error', calc.error);
		expressionEl.innerHTML = calc.expression || '&nbsp;';
		updateApplyState();
	}

	function startFresh(value) {
		calc.display = value;
		calc.waiting = false;
		calc.evaluated = false;
		calc.error = false;
	}

	function pressDigit(digit) {
		if (calc.error || calc.evaluated || calc.waiting) {
			startFresh(digit);
		} else if (calc.display === '0') {
			calc.display = digit;
		} else if (calc.display.replace(/[^0-9]/g, '').length < 12) {
			calc.display += digit;
		}
		renderCalculator();
	}

	function pressDot() {
		if (calc.error || calc.evaluated || calc.waiting) {
			startFresh('0,');
		} else if (!calc.display.includes(',')) {
			calc.display += ',';
		}
		renderCalculator();
	}

	function applyOperation(left, right, operator) {
		switch (operator) {
			case 'sum':
				return left + right;
			case 'sub':
				return left - right;
			case 'mlt':
				return left * right;
			case 'div':
				return right === 0 ? null : left / right;
			default:
				return right;
		}
	}

	function pressOperator(operator) {
		if (calc.error) {
			return;
		}
		const value = currentNumber();

		if (calc.operator && !calc.waiting) {
			const result = applyOperation(calc.accumulator, value, calc.operator);
			if (result === null) {
				setError('Divisao por zero');
				return;
			}
			calc.accumulator = result;
			calc.display = formatNumber(result);
		} else if (calc.operator === null || !calc.evaluated) {
			calc.accumulator = value;
		}

		calc.operator = operator;
		calc.waiting = true;
		calc.evaluated = false;
		calc.expression = `${formatNumber(calc.accumulator)} ${SYMBOLS[operator]}`;
		renderCalculator();
	}

	function pressEquals() {
		if (calc.error || calc.operator === null) {
			calc.evaluated = true;
			return;
		}
		const value = currentNumber();
		const result = applyOperation(calc.accumulator, value, calc.operator);
		calc.expression = `${formatNumber(calc.accumulator)} ${SYMBOLS[calc.operator]} ${formatNumber(value)} =`;

		if (result === null) {
			setError('Divisao por zero');
			return;
		}

		calc.display = formatNumber(result);
		calc.accumulator = null;
		calc.operator = null;
		calc.waiting = false;
		calc.evaluated = true;
		renderCalculator();
		updateApplyState();
	}

	function pressPercent() {
		if (calc.error) {
			return;
		}
		const original = currentNumber();
		const value = original / 100;
		calc.display = formatNumber(value);
		calc.expression = `${formatNumber(original)}%`;
		calc.evaluated = false;
		renderCalculator();
		updateApplyState();
	}

	function pressBackspace() {
		if (calc.error || calc.evaluated || calc.waiting) {
			startFresh('0');
		} else if (calc.display.length <= 1) {
			calc.display = '0';
		} else {
			calc.display = calc.display.slice(0, -1);
			if (calc.display === '' || calc.display === '-') {
				calc.display = '0';
			}
		}
		calc.expression = '';
		renderCalculator();
		updateApplyState();
	}

	function setError(message) {
		calc.error = true;
		calc.display = message;
		calc.expression = '';
		calc.accumulator = null;
		calc.operator = null;
		calc.waiting = false;
		calc.evaluated = true;
		renderCalculator();
		updateApplyState();
	}

	function resetCalculator() {
		calc.display = '0';
		calc.accumulator = null;
		calc.operator = null;
		calc.waiting = false;
		calc.evaluated = false;
		calc.expression = '';
		calc.error = false;
		renderCalculator();
		updateApplyState();
	}

	/* ---------- Vinculo com produto ---------- */

	function bindCombobox() {
		searchInput.addEventListener('focus', () => renderMenu());
		searchInput.addEventListener('click', () => renderMenu());
		searchInput.addEventListener('input', () => {
			state.activeIndex = -1;
			renderMenu();
		});
		searchInput.addEventListener('keydown', (event) => {
			if (event.key === 'ArrowDown') {
				event.preventDefault();
				moveActive(1);
			} else if (event.key === 'ArrowUp') {
				event.preventDefault();
				moveActive(-1);
			} else if (event.key === 'Enter') {
				event.preventDefault();
				if (state.activeIndex >= 0) {
					const item = visibleProducts()[state.activeIndex];
					if (item) {
						selectProduct(item);
					}
				}
			} else if (event.key === 'Escape') {
				hideMenu();
			}
		});
	}

	function visibleProducts() {
		const term = searchInput.value.trim().toLowerCase();
		if (!term) {
			return state.products.slice(0, 8);
		}
		return state.products
			.filter((item) => item.name.toLowerCase().includes(term))
			.slice(0, 8);
	}

	function renderMenu() {
		const items = visibleProducts();
		if (items.length === 0) {
			menu.innerHTML = '<div class="list-group-item small text-secondary">Nenhum produto na contagem aberta corresponde a busca.</div>';
		} else {
			menu.innerHTML = items.map((item, index) => `
				<button type="button" class="list-group-item list-group-item-action combobox-item ${index === state.activeIndex ? 'active' : ''}" data-index="${index}" role="option">
					<div class="d-flex justify-content-between align-items-center gap-2">
						<span class="fw-semibold">${App.escapeHtml(item.name)}</span>
						<span class="badge unit-badge">${item.unit}</span>
					</div>
					<small class="text-secondary">Anterior ${App.fmtQty(item.od_quantity)} ${item.unit} &middot; Principal ${App.fmtQty(item.quantity)} ${item.unit}</small>
				</button>
			`).join('');
			menu.querySelectorAll('.combobox-item').forEach((item) => {
				item.addEventListener('click', () => {
					const selected = items[Number(item.dataset.index)];
					if (selected) {
						selectProduct(selected);
					}
				});
			});
		}
		menu.classList.remove('d-none');
		searchInput.setAttribute('aria-expanded', 'true');
	}

	function hideMenu() {
		menu.classList.add('d-none');
		searchInput.setAttribute('aria-expanded', 'false');
		state.activeIndex = -1;
	}

	function moveActive(step) {
		const items = visibleProducts();
		if (items.length === 0) {
			return;
		}
		state.activeIndex = (state.activeIndex + step + items.length) % items.length;
		renderMenu();
	}

	function selectProduct(product) {
		state.selected = product;
		searchInput.value = product.name;
		hideMenu();
		selectedBox.classList.remove('d-none');
		updateSelectedInfo();
		updateApplyState();
	}

	function clearSelection() {
		state.selected = null;
		searchInput.value = '';
		selectedBox.classList.add('d-none');
		updateApplyState();
		searchInput.focus();
	}

	function updateSelectedInfo() {
		if (!state.selected) {
			return;
		}
		const product = state.selected;
		selectedName.textContent = product.name;
		let meta =
			`Anterior ${App.fmtQty(product.od_quantity)} ${product.unit} ` +
			`&middot; Principal ${App.fmtQty(product.quantity)} ${product.unit}`;
		if (product.grams !== null && product.grams !== undefined) {
			meta += ` &middot; GR ${App.fmtQty(product.grams)} g`;
		}
		if (product.consolidated !== null && product.consolidated !== undefined) {
			meta += ` &middot; Total ${App.fmtQty(product.consolidated)} ${product.unit}`;
		}
		selectedMeta.innerHTML = meta;
		selectedAlert.innerHTML = App.variationBadge(product.variation);
	}

	function setMode(mode) {
		state.mode = ['set', 'add', 'subtract'].includes(mode) ? mode : 'set';
		document.querySelectorAll('[data-apply-mode]').forEach((button) => {
			const active = button.dataset.applyMode === state.mode;
			button.classList.toggle('active', active);
			button.setAttribute('aria-pressed', active ? 'true' : 'false');
		});
		updateApplyState();
	}

	function baseQuantity() {
		if (!state.selected) {
			return 0;
		}
		const base = Number(state.selected.quantity);
		return Number.isFinite(base) ? base : 0;
	}

	function computedQuantity() {
		if (!state.selected || calc.error) {
			return null;
		}
		const result = Math.round(currentNumber() * 1000) / 1000;
		let value = result;
		if (state.mode === 'subtract') {
			value = baseQuantity() - result;
		} else if (state.mode === 'add') {
			value = baseQuantity() + result;
		}
		return Math.round(value * 1000) / 1000;
	}

	function updateApplyState() {
		const computed = computedQuantity();
		const canApply = Boolean(state.selected) && !state.closed
			&& !calc.error && computed !== null && computed >= 0;
		applyButton.disabled = !canApply;

		if (!state.selected) {
			applyHint.textContent = 'Selecione um produto para aplicar o resultado.';
		} else if (state.closed) {
			applyHint.innerHTML = '<i class="bi bi-lock-fill me-1"></i>Contagem finalizada: aplicacao bloqueada.';
		} else if (calc.error) {
			applyHint.textContent = 'Corrija o calculo antes de aplicar.';
		} else if (computed !== null && computed < 0) {
			applyHint.innerHTML =
				`<i class="bi bi-exclamation-triangle me-1"></i>O resultado deixaria a quantidade negativa ` +
				`(atual ${App.fmtQty(baseQuantity())} ${state.selected.unit}). Ajuste o calculo ou use Adicionar.`;
		} else if (computed !== null) {
			const result = Math.round(currentNumber() * 1000) / 1000;
			const gramsNote = state.selected.grams !== null && state.selected.grams !== undefined
				? ' A gramagem lancada sera mantida.'
				: '';
			if (state.mode === 'set') {
				applyHint.innerHTML =
					`Definir <strong>${App.fmtQty(computed)} ${state.selected.unit}</strong> em ` +
					`${App.escapeHtml(state.selected.name)} (atual ${App.fmtQty(baseQuantity())}).${gramsNote}`;
			} else {
				const symbol = state.mode === 'subtract' ? '\u2212' : '+';
				applyHint.innerHTML =
					`${App.fmtQty(baseQuantity())} ${symbol} ${App.fmtQty(result)} = ` +
					`<strong>${App.fmtQty(computed)} ${state.selected.unit}</strong> em ` +
					`${App.escapeHtml(state.selected.name)}.${gramsNote}`;
			}
		}
	}

	async function applyResult() {
		if (!state.selected || state.closed) {
			return;
		}
		const computed = computedQuantity();
		if (computed === null || !Number.isFinite(computed)) {
			App.toast('Calcule um valor valido antes de aplicar.', 'warning');
			return;
		}
		if (computed < 0) {
			App.toast('A quantidade nao pode ficar negativa.', 'danger');
			return;
		}

		const previous = baseQuantity();
		const result = Math.round(currentNumber() * 1000) / 1000;
		const mode = state.mode;

		applyButton.disabled = true;
		const original = applyButton.innerHTML;
		applyButton.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Aplicando...';

		const response = await App.api(`/count/item/${state.selected.id}`, {
			method: 'PATCH',
			body: { quantity: computed },
		});

		applyButton.innerHTML = original;

		if (!response.ok) {
			if (response.status === 409) {
				state.closed = true;
				updateClosedNote();
				App.toast(response.message, 'warning');
				await refreshProducts();
			} else {
				App.toast(response.message || 'Nao foi possivel aplicar o resultado.', 'danger');
			}
			updateApplyState();
			return;
		}

		state.selected = response.data.product;
		const index = state.products.findIndex((item) => item.id === state.selected.id);
		if (index >= 0) {
			state.products[index] = state.selected;
		}
		updateSelectedInfo();
		updateApplyState();

		if (mode === 'set') {
			App.toast(
				`Quantidade de ${state.selected.name} definida como ` +
				`${App.fmtQty(computed)} ${state.selected.unit}.`,
				'success'
			);
		} else {
			const symbol = mode === 'subtract' ? '\u2212' : '+';
			const verb = mode === 'subtract' ? 'Subtraido' : 'Adicionado';
			App.toast(
				`${verb} ${App.fmtQty(result)} ${state.selected.unit}: ` +
				`${App.fmtQty(previous)} ${symbol} ${App.fmtQty(result)} = ` +
				`${App.fmtQty(computed)} ${state.selected.unit} em ${state.selected.name}.`,
				'success'
			);
		}
	}
})();
