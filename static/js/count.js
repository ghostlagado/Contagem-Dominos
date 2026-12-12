(() => {
	'use strict';

	const state = {
		data: null,
		closed: false,
		search: '',
		dirty: new Set(),
		timers: new Map(),
		chains: new Map(),
	};

	const MAX_GRAMS = 999;

	const tbody = document.getElementById('products-body');
	const searchInput = document.getElementById('search');
	const btnOpenClose = document.getElementById('btn-open-close');
	const confirmClose = document.getElementById('confirm-close');
	const closedAlert = document.getElementById('closed-alert');
	const reportLink = document.getElementById('report-link');
	const weeklyNote = document.getElementById('weekly-note');
	const toast = App.toast;

	let closeModal = null;

	document.addEventListener('DOMContentLoaded', () => {
		closeModal = new bootstrap.Modal(document.getElementById('closeModal'));
		searchInput.addEventListener('input', () => {
			state.search = searchInput.value.trim().toLowerCase();
			renderTable(true);
		});
		confirmClose.addEventListener('click', closeDay);
		window.addEventListener('beforeunload', (event) => {
			if (state.dirty.size > 0 && !state.closed) {
				event.preventDefault();
				event.returnValue = '';
			}
		});
		load();
	});

	async function load() {
		const result = await App.api('/count');
		if (!result.ok) {
			toast(result.message || 'Falha ao carregar a contagem.', 'danger');
			return;
		}
		state.data = result.data;
		state.closed = Boolean(result.data.closed);
		state.dirty.clear();
		state.timers.forEach((timer) => clearTimeout(timer));
		state.timers.clear();
		renderHeader();
		renderStats();
		renderTable();
		updateCloseState();
	}

	function products() {
		return (state.data && state.data.products) || [];
	}

	function findProduct(id) {
		return products().find((item) => item.id === id) || null;
	}

	function filteredProducts() {
		if (!state.search) {
			return products();
		}
		return products().filter((item) =>
			item.name.toLowerCase().includes(state.search)
		);
	}

	function renderHeader() {
		const data = state.data;
		if (!data) {
			return;
		}

		document.getElementById('date-info').textContent =
			`${App.capitalize(App.formatLongDate(data.date))} \u00b7 ${data.is_sunday ? 'domingo' : 'contagem diaria'}`;

		const statusChip = document.getElementById('status-chip');
		statusChip.textContent = data.closed ? 'Dia finalizado' : 'Contagem aberta';
		statusChip.className = `badge ${data.closed ? 'text-bg-warning' : 'badge-soft-success'}`;

		closedAlert.classList.toggle('d-none', !data.closed);
		if (data.closed) {
			reportLink.href = data.closing_id
				? `/relatorios?closing=${data.closing_id}`
				: '/relatorios';
			closedAlert.classList.add('d-flex');
		} else {
			closedAlert.classList.remove('d-flex');
		}

		weeklyNote.classList.add('d-none');
		weeklyNote.classList.remove('d-flex');
		if (data.hidden_weekly > 0 && !data.is_sunday) {
			weeklyNote.innerHTML = `<i class="bi bi-calendar-week me-1"></i>${data.hidden_weekly} produto(s) semanal(is) ficam ocultos ate domingo e nao participam do fechamento de hoje.`;
			weeklyNote.classList.remove('d-none');
		} else if (data.is_sunday && data.stats.weekly > 0) {
			weeklyNote.innerHTML = `<i class="bi bi-calendar-check me-1"></i>Contagem de domingo: ${data.stats.weekly} produto(s) semanal(is) incluido(s).`;
			weeklyNote.classList.remove('d-none');
		}

		renderToleranceHint();
	}

	function renderToleranceHint() {
		const tolerance = state.data && state.data.tolerance;
		if (!tolerance) {
			return;
		}
		const parts = ['KG', 'UN'].map((unit) => {
			const limits = tolerance[unit];
			if (!limits) {
				return '';
			}
			return `${unit}: desperdicio &gt; ${App.fmtPct(limits.waste_pct)} \u00b7 sobra &gt; ${App.fmtPct(limits.surplus_pct)} \u00b7 min. ${App.fmtQty(limits.min_diff)}`;
		});
		document.getElementById('tolerance-hint').innerHTML =
			`<i class="bi bi-sliders me-1"></i>Tolerancia \u2014 ${parts.join(' | ')} ` +
			`<a href="/configuracoes" class="link-secondary">ajustar</a>`;
	}

	function renderStats() {
		const items = products();
		const counted = items.filter((item) => item.quantity !== null).length;
		const pending = items.length - counted;
		const alerts = items.filter((item) =>
			['waste', 'surplus'].includes(item.variation.status)
		).length;

		document.getElementById('stat-total').textContent = items.length;
		document.getElementById('stat-counted').textContent = counted;
		document.getElementById('stat-pending').textContent = pending;
		document.getElementById('stat-alerts').textContent = alerts;

		const progressChip = document.getElementById('progress-chip');
		progressChip.textContent = `${counted}/${items.length} contados`;
		progressChip.className = `badge ${pending === 0 && items.length > 0 ? 'badge-soft-success' : 'badge-soft-secondary'}`;
	}

	function captureUnsaved() {
		const values = new Map();
		tbody.querySelectorAll('.qty-input[data-id], .grams-input[data-id]').forEach((input) => {
			const key = `${input.dataset.id}:${input.dataset.field}`;
			if (state.dirty.has(key)) {
				values.set(key, input.value);
			}
		});
		return values;
	}

	function renderTable(restoreUnsaved = false) {
		if (!state.data) {
			return;
		}
		const unsaved = restoreUnsaved ? captureUnsaved() : new Map();
		const list = filteredProducts();

		if (list.length === 0) {
			const empty = products().length === 0
				? `<i class="bi bi-inbox"></i>Nenhum produto cadastrado. <a href="/produtos">Cadastre produtos</a> para iniciar a contagem.`
				: '<i class="bi bi-search"></i>Nenhum produto encontrado para esta busca.';
			tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state">${empty}</div></td></tr>`;
			return;
		}

		tbody.innerHTML = list.map((product) => rowHtml(product, unsaved)).join('');
		bindRows();
	}

	function rowHtml(product, unsaved) {
		const variation = product.variation;
		const rowClass = variation.status === 'waste' || variation.status === 'surplus'
			? App.rowClass(variation.status)
			: '';
		const quantityValue = unsaved.has(`${product.id}:quantity`)
			? unsaved.get(`${product.id}:quantity`)
			: App.inputValue(product.quantity);
		const gramsValue = unsaved.has(`${product.id}:grams`)
			? unsaved.get(`${product.id}:grams`)
			: App.inputValue(product.grams);
		const disabled = state.closed ? 'disabled' : '';
		const weeklyBadge = product.repeat === 'weekly'
			? '<span class="badge badge-soft-primary">Semanal</span>'
			: '';

		return `
			<tr data-id="${product.id}" class="${rowClass}">
				<td class="product-cell" data-label="Produto">
					<div class="d-flex align-items-center gap-2 flex-wrap">
						<span class="fw-semibold">${App.escapeHtml(product.name)}</span>
						${weeklyBadge}
					</div>
				</td>
				<td class="text-center unit-cell" data-label="Un.">
					<span class="badge unit-badge">${product.unit}</span>
				</td>
				<td class="text-end num text-secondary" data-label="Anterior">${App.fmtQty(product.od_quantity)}</td>
				<td data-label="KG/UN">
					<div class="input-group input-group-sm qty-group">
						<input
							type="number"
							inputmode="decimal"
							class="form-control qty-input"
							data-id="${product.id}"
							data-field="quantity"
							min="0"
							step="${App.stepFor(product.unit)}"
							value="${quantityValue}"
							placeholder="--"
							aria-label="Quantidade principal de ${App.escapeHtml(product.name)}"
							${disabled}
						>
						<span class="input-group-text">${product.unit}</span>
					</div>
				</td>
				<td data-label="GR">
					<div class="input-group input-group-sm grams-group">
						<input
							type="number"
							inputmode="numeric"
							class="form-control grams-input"
							data-id="${product.id}"
							data-field="grams"
							min="0"
							max="${MAX_GRAMS}"
							step="1"
							value="${gramsValue}"
							placeholder="0"
							aria-label="Gramagem adicional de ${App.escapeHtml(product.name)}"
							${disabled}
						>
						<span class="input-group-text">g</span>
					</div>
				</td>
				<td class="text-end consolidated-cell" data-label="Consolidado">${consolidatedHtml(product)}</td>
				<td class="text-end alert-cell" data-label="Alerta">${App.variationBadge(variation)}</td>
			</tr>
		`;
	}

	function consolidatedHtml(product) {
		if (product.consolidated === null || product.consolidated === undefined) {
			return '<span class="text-secondary">\u2014</span>';
		}
		const variation = product.variation;
		let aux = '';
		if (variation.status === 'first') {
			aux = '<div class="diff-aux text-secondary">1a contagem</div>';
		} else if (variation.diff !== null && variation.diff !== undefined) {
			const diff = variation.diff;
			const sign = diff > 0 ? '+' : diff < 0 ? '\u2212' : '';
			const cls = diff < 0 ? 'text-danger' : diff > 0 ? 'text-warning' : 'text-secondary';
			aux = `<div class="diff-aux ${cls}">${sign}${App.fmtQty(Math.abs(diff))} ${product.unit} \u00b7 ${sign}${App.fmtPct(variation.pct)}</div>`;
		}
		return `<span class="total">${App.fmtQty(product.consolidated)} ${product.unit}</span>${aux}`;
	}

	function bindRows() {
		tbody.querySelectorAll('.qty-input, .grams-input').forEach((input) => {
			const id = Number(input.dataset.id);
			const field = input.dataset.field;

			input.addEventListener('input', () => {
				input.classList.remove('is-invalid');
				state.dirty.add(`${id}:${field}`);
				const key = `${id}:${field}`;
				const timer = state.timers.get(key);
				if (timer) {
					clearTimeout(timer);
				}
				state.timers.set(key, setTimeout(() => save(id, field), 650));
			});

			input.addEventListener('change', () => save(id, field));

			input.addEventListener('keydown', (event) => {
				if (event.key === 'Enter') {
					event.preventDefault();
					save(id, field);
					focusNext(input);
				}
			});
		});
	}

	function focusNext(currentInput) {
		const inputs = Array.from(tbody.querySelectorAll('.qty-input, .grams-input'));
		const index = inputs.indexOf(currentInput);
		const next = inputs[index + 1];
		if (next) {
			next.focus();
			next.select();
		}
	}

	function save(id, field) {
		const key = `${id}:${field}`;
		const previous = state.chains.get(key) || Promise.resolve();
		const next = previous
			.then(() => doSave(id, field))
			.catch(() => {});
		state.chains.set(key, next);
		return next;
	}

	async function doSave(id, field) {
		const selector = field === 'quantity' ? '.qty-input' : '.grams-input';
		const input = tbody.querySelector(
			`${selector}[data-id="${id}"]`
		);
		if (!input || state.closed) {
			return;
		}

		const raw = input.value.trim();
		let value = null;
		if (raw !== '') {
			value = Number(raw);
			const invalid = !Number.isFinite(value) || value < 0
				|| (field === 'grams' && value > MAX_GRAMS);
			if (invalid) {
				input.classList.add('is-invalid');
				toast(
					field === 'grams'
						? 'Gramagem invalida. Use um valor entre 0 e 999 g.'
						: 'Quantidade invalida. Use um numero maior ou igual a zero.',
					'danger'
				);
				return;
			}
		}

		const key = `${id}:${field}`;
		const timer = state.timers.get(key);
		if (timer) {
			clearTimeout(timer);
			state.timers.delete(key);
		}
		state.dirty.delete(key);

		const result = await App.api(`/count/item/${id}`, {
			method: 'PATCH',
			body: { [field]: value },
		});

		if (!result.ok) {
			state.dirty.add(key);
			if (result.status === 409) {
				toast(result.message, 'warning');
				await load();
				return;
			}
			input.classList.add('is-invalid');
			toast(result.message || 'Nao foi possivel salvar. Tente novamente.', 'danger');
			return;
		}

		const product = result.data.product;
		const index = products().findIndex((item) => item.id === product.id);
		if (index >= 0) {
			products()[index] = product;
		}
		updateRow(product);
		renderStats();
		updateCloseState();
	}

	function updateRow(product) {
		const row = tbody.querySelector(`tr[data-id="${product.id}"]`);
		if (!row) {
			return;
		}
		row.classList.toggle('row-waste', product.variation.status === 'waste');
		row.classList.toggle('row-surplus', product.variation.status === 'surplus');
		row.querySelector('.consolidated-cell').innerHTML = consolidatedHtml(product);
		row.querySelector('.alert-cell').innerHTML = App.variationBadge(product.variation);

		const quantityInput = row.querySelector('.qty-input');
		if (
			quantityInput
			&& document.activeElement !== quantityInput
			&& !state.dirty.has(`${product.id}:quantity`)
		) {
			quantityInput.value = App.inputValue(product.quantity);
		}
		const gramsInput = row.querySelector('.grams-input');
		if (
			gramsInput
			&& document.activeElement !== gramsInput
			&& !state.dirty.has(`${product.id}:grams`)
		) {
			gramsInput.value = App.inputValue(product.grams);
		}
	}

	function updateCloseState() {
		const items = products();
		const pending = items.filter((item) => item.quantity === null).length;
		btnOpenClose.disabled = state.closed || items.length === 0;
		confirmClose.disabled = pending > 0 || state.closed;

		const warning = document.getElementById('close-pending-warning');
		if (pending > 0) {
			warning.innerHTML = `<i class="bi bi-exclamation-circle me-1"></i>${pending} produto(s) ainda sem quantidade principal. Preencha todos antes de finalizar.`;
			warning.classList.remove('d-none');
		} else {
			warning.classList.add('d-none');
		}

		const footer = document.getElementById('footer-hint');
		if (state.closed) {
			footer.innerHTML = '<i class="bi bi-lock-fill me-1"></i>Dia finalizado. Consulte o historico ou gere o relatorio para o Pulse.';
		}
	}

	async function closeDay() {
		if (state.closed) {
			return;
		}
		confirmClose.disabled = true;
		const spinner = confirmClose.querySelector('.spinner-border');
		spinner.classList.remove('d-none');

		const result = await App.api('/count/close', {
			method: 'POST',
			body: { confirm: true },
		});

		spinner.classList.add('d-none');

		if (!result.ok) {
			toast(result.message || 'Nao foi possivel finalizar o dia.', result.status === 409 ? 'warning' : 'danger');
			if (result.status === 409) {
				await load();
			} else {
				updateCloseState();
			}
			return;
		}

		toast('Dia finalizado! Historico registrado com sucesso.', 'success');
		if (closeModal) {
			closeModal.hide();
		}
		await load();
	}
})();
