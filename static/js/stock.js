(() => {
	'use strict';

	const state = {
		products: [],
		entries: [],
		page: 1,
		pages: 1,
		perPage: 20,
	};

	const form = document.getElementById('entry-form');
	const productSelect = document.getElementById('entry-product');
	const quantityInput = document.getElementById('entry-quantity');
	const unitSelect = document.getElementById('entry-unit');
	const datetimeInput = document.getElementById('entry-datetime');
	const noteInput = document.getElementById('entry-note');
	const submitButton = document.getElementById('entry-submit');
	const hint = document.getElementById('entry-product-hint');
	const tbody = document.getElementById('entries-body');
	const cards = document.getElementById('entries-cards');
	const filterProduct = document.getElementById('filter-product');
	const filterDate = document.getElementById('filter-date');
	const summary = document.getElementById('entries-summary');
	const pageInfo = document.getElementById('entries-page-info');
	const prevButton = document.getElementById('entries-prev');
	const nextButton = document.getElementById('entries-next');

	document.addEventListener('DOMContentLoaded', () => {
		setDefaultDatetime();
		form.addEventListener('submit', submitEntry);
		productSelect.addEventListener('change', () => updateUnitOptions());
		filterProduct.addEventListener('change', () => { state.page = 1; loadEntries(); });
		filterDate.addEventListener('change', () => { state.page = 1; loadEntries(); });
		document.getElementById('filter-clear').addEventListener('click', () => {
			filterProduct.value = '';
			filterDate.value = '';
			state.page = 1;
			loadEntries();
		});
		prevButton.addEventListener('click', () => {
			if (state.page > 1) {
				state.page -= 1;
				loadEntries();
			}
		});
		nextButton.addEventListener('click', () => {
			if (state.page < state.pages) {
				state.page += 1;
				loadEntries();
			}
		});
		App.live.onScopes(['stock', 'count'], (payload) => {
			if (payload && payload.reason === 'reconnected') {
				loadProducts();
			}
			loadEntries();
		});
		loadProducts();
		loadEntries();
	});

	function setDefaultDatetime() {
		const now = new Date();
		const pad = (value) => String(value).padStart(2, '0');
		datetimeInput.value =
			`${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}` +
			`T${pad(now.getHours())}:${pad(now.getMinutes())}`;
	}

	async function loadProducts() {
		const result = await App.api('/products');
		if (!result.ok) {
			App.toast(result.message || 'Falha ao carregar os produtos.', 'danger');
			return;
		}
		state.products = result.data || [];
		const current = productSelect.value;
		const filterCurrent = filterProduct.value;
		productSelect.innerHTML = '<option value="">Selecione o produto</option>' +
			state.products.map((product) =>
				`<option value="${product.id}">${App.escapeHtml(product.name)} (${product.unit})</option>`
			).join('');
		filterProduct.innerHTML = '<option value="">Todos os produtos</option>' +
			state.products.map((product) =>
				`<option value="${product.id}">${App.escapeHtml(product.name)}</option>`
			).join('');
		if (state.products.some((item) => String(item.id) === current)) {
			productSelect.value = current;
		}
		if (state.products.some((item) => String(item.id) === filterCurrent)) {
			filterProduct.value = filterCurrent;
		}
		updateUnitOptions();
	}

	function selectedProduct() {
		return state.products.find((item) => String(item.id) === productSelect.value) || null;
	}

	function updateUnitOptions() {
		const product = selectedProduct();
		if (!product) {
			unitSelect.innerHTML = '<option value="">--</option>';
			hint.classList.add('d-none');
			return;
		}
		const units = product.unit === 'KG' ? ['KG', 'GR'] : ['UN'];
		unitSelect.innerHTML = units.map((unit) =>
			`<option value="${unit}">${unit}</option>`
		).join('');
		const previousQuantity = product.od_quantity !== null && product.od_quantity !== undefined
			? ` &middot; anterior ${App.fmtQty(product.od_quantity)} ${product.unit}`
			: '';
		const reference = product.consumption_per_order !== null && product.consumption_per_order !== undefined
			? ` &middot; referencia ${App.fmtQty(product.consumption_per_order)} ${product.unit}/pedido`
			: '';
		hint.innerHTML =
			`Unidade base <strong>${product.unit}</strong>${previousQuantity}${reference}` +
			(product.unit === 'KG' ? '. Entradas em GR sao convertidas para KG.' : '.');
		hint.classList.remove('d-none');
	}

	function filterParams() {
		const params = new URLSearchParams();
		params.set('page', String(state.page));
		params.set('per_page', String(state.perPage));
		if (filterProduct.value) {
			params.set('product_id', filterProduct.value);
		}
		if (filterDate.value) {
			params.set('date', filterDate.value);
		}
		return params;
	}

	async function loadEntries() {
		const result = await App.api(`/stock/entries?${filterParams().toString()}`);
		if (!result.ok) {
			renderError(result.message || 'Falha ao carregar as entradas.');
			return;
		}
		state.entries = result.data.entries || [];
		state.page = result.data.page || 1;
		state.pages = result.data.pages || 1;
		summary.textContent = `${result.data.total} entrada(s) no filtro`;
		pageInfo.textContent = `Pagina ${state.page} de ${state.pages}`;
		prevButton.disabled = state.page <= 1;
		nextButton.disabled = state.page >= state.pages;
		render();
	}

	function renderError(message) {
		const content = `<div class="empty-state text-danger"><i class="bi bi-exclamation-triangle"></i>${App.escapeHtml(message)}</div>`;
		tbody.innerHTML = `<tr><td colspan="5">${content}</td></tr>`;
		cards.innerHTML = content;
	}

	function quantityHtml(entry) {
		const updated = entry.occurred_at ? '' : '';
		if (entry.entered_unit === 'GR') {
			return `<span class="fw-semibold">${App.fmtQty(entry.entered_quantity)} GR</span>` +
				`<div class="small text-secondary">= ${App.fmtQty(entry.quantity)} KG</div>${updated}`;
		}
		return `<span class="fw-semibold">${App.fmtQty(entry.entered_quantity)} ${entry.entered_unit}</span>` +
			(entry.entered_unit !== entry.unit ? `<div class="small text-secondary">= ${App.fmtQty(entry.quantity)} ${entry.unit}</div>` : '');
	}

	function linksHtml(entry) {
		const parts = [];
		if (entry.closing_id) {
			parts.push(`<span class="badge badge-soft-secondary">Ciclo #${entry.closing_id}</span>`);
		} else {
			parts.push('<span class="badge badge-soft-warning">Sem ciclo aberto</span>');
		}
		if (entry.actor) {
			parts.push(`<span class="small text-secondary">${App.escapeHtml(entry.actor)}</span>`);
		}
		return `<div class="d-flex flex-wrap gap-1 mt-1">${parts.join('')}</div>`;
	}

	function render() {
		if (state.entries.length === 0) {
			const content = '<div class="empty-state"><i class="bi bi-box"></i>Nenhuma entrada registrada para este filtro.</div>';
			tbody.innerHTML = `<tr><td colspan="5">${content}</td></tr>`;
			cards.innerHTML = content;
			return;
		}
		tbody.innerHTML = state.entries.map((entry) => `
			<tr>
				<td>
					<div class="fw-semibold">${App.escapeHtml(entry.product_name)}</div>
					${linksHtml(entry)}
				</td>
				<td class="text-end num">${quantityHtml(entry)}</td>
				<td class="text-center"><span class="badge unit-badge">${entry.entered_unit}</span></td>
				<td class="small">${App.formatDateTime(entry.occurred_at)}<div class="text-secondary">Operacional ${App.formatShortDate(entry.operational_date)}</div></td>
				<td class="small text-secondary">${entry.note ? App.escapeHtml(entry.note) : '\u2014'}</td>
			</tr>
		`).join('');
		cards.innerHTML = state.entries.map((entry) => `
			<div class="stock-card border rounded-3 p-3 mb-2">
				<div class="d-flex justify-content-between align-items-start gap-2">
					<div class="fw-semibold">${App.escapeHtml(entry.product_name)}</div>
					<span class="badge unit-badge">${entry.entered_unit}</span>
				</div>
				<div class="num mt-1">${quantityHtml(entry)}</div>
				<div class="small text-secondary mt-1"><i class="bi bi-clock me-1"></i>${App.formatDateTime(entry.occurred_at)}</div>
				${entry.note ? `<div class="small mt-1">${App.escapeHtml(entry.note)}</div>` : ''}
				${linksHtml(entry)}
			</div>
		`).join('');
	}

	async function submitEntry(event) {
		event.preventDefault();
		const product = selectedProduct();
		const quantity = Number(String(quantityInput.value).replace(',', '.'));
		if (!product) {
			App.toast('Selecione o produto da entrada.', 'warning');
			return;
		}
		if (!Number.isFinite(quantity) || quantity <= 0) {
			quantityInput.classList.add('is-invalid');
			return;
		}
		quantityInput.classList.remove('is-invalid');

		const body = {
			product_id: product.id,
			quantity,
			unit: unitSelect.value || product.unit,
			note: noteInput.value.trim(),
		};
		if (datetimeInput.value) {
			body.occurred_at = datetimeInput.value;
		}

		submitButton.disabled = true;
		submitButton.querySelector('.spinner-border').classList.remove('d-none');
		const result = await App.api('/stock/entries', { method: 'POST', body });
		submitButton.disabled = false;
		submitButton.querySelector('.spinner-border').classList.add('d-none');

		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel registrar a entrada.', 'danger');
			return;
		}

		App.toast(
			`Entrada registrada: ${App.fmtQty(body.quantity)} ${body.unit} de ${product.name}.`,
			'success'
		);
		quantityInput.value = '';
		noteInput.value = '';
		setDefaultDatetime();
		state.page = 1;
		loadEntries();
	}
})();
