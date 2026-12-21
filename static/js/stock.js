(() => {
	'use strict';

	const DRAFT_KEY = 'dominos-stock-entry-draft';

	const state = {
		products: [],
		entries: [],
		page: 1,
		pages: 1,
		perPage: 20,
		search: '',
	};

	const form = document.getElementById('bulk-entry-form');
	const productsBody = document.getElementById('bulk-products-body');
	const emptyFilter = document.getElementById('bulk-empty-filter');
	const searchInput = document.getElementById('entry-search');
	const datetimeInput = document.getElementById('entry-datetime');
	const noteInput = document.getElementById('entry-note');
	const errorBox = document.getElementById('bulk-entry-error');
	const filledCount = document.getElementById('bulk-filled-count');
	const clearButton = document.getElementById('bulk-clear');
	const submitButton = document.getElementById('bulk-submit');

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
		restoreDraft();
		form.addEventListener('submit', submitEntries);
		searchInput.addEventListener('input', () => {
			state.search = searchInput.value.trim().toLowerCase();
			applySearch();
		});
		clearButton.addEventListener('click', clearQuantities);
		noteInput.addEventListener('input', saveDraft);
		datetimeInput.addEventListener('change', saveDraft);
		productsBody.addEventListener('input', (event) => {
			if (event.target.matches('[data-quantity]')) {
				event.target.classList.remove('is-invalid');
				updateFilledCount();
				saveDraft();
			}
		});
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

	function draftValues() {
		const quantities = {};
		productsBody.querySelectorAll('[data-quantity]').forEach((input) => {
			const value = input.value.trim();
			if (value !== '') {
				quantities[input.dataset.productId] = value;
			}
		});
		return {
			quantities,
			note: noteInput.value,
			occurred_at: datetimeInput.value,
		};
	}

	function saveDraft() {
		try {
			window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draftValues()));
		} catch (error) {
			// armazenamento indisponivel: o formulario continua funcionando em memoria
		}
	}

	function restoreDraft() {
		try {
			const raw = window.sessionStorage.getItem(DRAFT_KEY);
			if (!raw) {
				return;
			}
			const draft = JSON.parse(raw);
			if (draft && typeof draft.note === 'string') {
				noteInput.value = draft.note;
			}
			if (draft && typeof draft.occurred_at === 'string' && draft.occurred_at) {
				datetimeInput.value = draft.occurred_at;
			}
		} catch (error) {
			// rascunho invalido: ignora
		}
	}

	function savedQuantities() {
		try {
			const raw = window.sessionStorage.getItem(DRAFT_KEY);
			const draft = raw ? JSON.parse(raw) : null;
			return draft && draft.quantities ? draft.quantities : {};
		} catch (error) {
			return {};
		}
	}

	function clearDraft() {
		try {
			window.sessionStorage.removeItem(DRAFT_KEY);
		} catch (error) {
			// ignora
		}
	}

	async function loadProducts() {
		const result = await App.api('/products');
		if (!result.ok) {
			App.toast(result.message || 'Falha ao carregar os produtos.', 'danger');
			return;
		}
		state.products = result.data || [];

		const filterCurrent = filterProduct.value;
		filterProduct.innerHTML = '<option value="">Todos os produtos</option>' +
			state.products.map((product) =>
				`<option value="${product.id}">${App.escapeHtml(product.name)}</option>`
			).join('');
		if (state.products.some((item) => String(item.id) === filterCurrent)) {
			filterProduct.value = filterCurrent;
		}
		renderProducts();
	}

	function renderProducts() {
		if (state.products.length === 0) {
			productsBody.innerHTML = `
				<tr>
					<td colspan="4">
						<div class="empty-state">
							<i class="bi bi-box"></i>Nenhum produto cadastrado.
							<a class="btn btn-sm btn-primary mt-3" href="/produtos">Cadastrar produtos</a>
						</div>
					</td>
				</tr>
			`;
			filledCount.textContent = '';
			return;
		}
		const drafts = savedQuantities();
		productsBody.innerHTML = state.products.map((product) => {
			const value = drafts[String(product.id)] !== undefined ? drafts[String(product.id)] : '';
			return `
				<tr data-row data-name="${App.escapeHtml(product.name.toLowerCase())}">
					<td class="text-end num text-secondary small">#${product.id}</td>
					<td class="fw-semibold">${App.escapeHtml(product.name)}</td>
					<td class="text-center"><span class="badge unit-badge">${product.unit}</span></td>
					<td class="text-end">
						<input
							class="form-control form-control-sm text-end num bulk-qty-input"
							type="number"
							min="0.001"
							step="0.001"
							inputmode="decimal"
							placeholder="--"
							aria-label="Quantidade de ${App.escapeHtml(product.name)} em ${product.unit}"
							data-product-id="${product.id}"
							data-quantity
							value="${App.escapeHtml(value)}"
						>
					</td>
				</tr>
			`;
		}).join('');
		updateFilledCount();
		applySearch();
	}

	function applySearch() {
		const rows = productsBody.querySelectorAll('[data-row]');
		let visible = 0;
		rows.forEach((row) => {
			const matches = !state.search || row.dataset.name.includes(state.search);
			row.classList.toggle('d-none', !matches);
			if (matches) {
				visible += 1;
			}
		});
		emptyFilter.classList.toggle('d-none', rows.length === 0 || visible > 0);
	}

	function updateFilledCount() {
		const filled = Array.from(productsBody.querySelectorAll('[data-quantity]'))
			.filter((input) => input.value.trim() !== '').length;
		filledCount.textContent = `${filled} produto(s) preenchido(s)`;
	}

	function clearQuantities() {
		productsBody.querySelectorAll('[data-quantity]').forEach((input) => {
			input.value = '';
			input.classList.remove('is-invalid');
		});
		errorBox.classList.add('d-none');
		updateFilledCount();
		saveDraft();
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
		if (entry.entered_unit === 'GR') {
			return `<span class="fw-semibold">${App.fmtQty(entry.entered_quantity)} GR</span>` +
				`<div class="small text-secondary">= ${App.fmtQty(entry.quantity)} KG</div>`;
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

	async function submitEntries(event) {
		event.preventDefault();
		errorBox.classList.add('d-none');
		const items = [];
		let invalid = false;
		productsBody.querySelectorAll('[data-quantity]').forEach((input) => {
			const raw = input.value.trim();
			input.classList.remove('is-invalid');
			if (raw === '') {
				return;
			}
			const quantity = Number(raw.replace(',', '.'));
			if (!Number.isFinite(quantity) || quantity <= 0) {
				input.classList.add('is-invalid');
				invalid = true;
				return;
			}
			const product = state.products.find((item) => String(item.id) === input.dataset.productId);
			if (!product) {
				return;
			}
			items.push({
				product_id: product.id,
				quantity,
				unit: product.unit,
			});
		});

		if (invalid) {
			errorBox.textContent = 'Existem quantidades invalidas. Informe valores maiores que zero ou deixe a linha em branco.';
			errorBox.classList.remove('d-none');
			return;
		}
		if (items.length === 0) {
			errorBox.textContent = 'Informe a quantidade de pelo menos um produto.';
			errorBox.classList.remove('d-none');
			return;
		}

		const body = {
			items,
			note: noteInput.value.trim(),
		};
		if (datetimeInput.value) {
			body.occurred_at = datetimeInput.value;
		}

		submitButton.disabled = true;
		submitButton.querySelector('.spinner-border').classList.remove('d-none');
		const result = await App.api('/stock/entries/bulk', { method: 'POST', body });
		submitButton.disabled = false;
		submitButton.querySelector('.spinner-border').classList.add('d-none');

		if (!result.ok) {
			const message = result.message || 'Nao foi possivel registrar as entradas.';
			errorBox.textContent = message;
			errorBox.classList.remove('d-none');
			App.toast(message, 'danger');
			return;
		}

		const count = result.data.created_count || items.length;
		App.toast(`${count} entrada(s) registrada(s) com sucesso.`, 'success');
		clearDraft();
		productsBody.querySelectorAll('[data-quantity]').forEach((input) => {
			input.value = '';
			input.classList.remove('is-invalid');
		});
		noteInput.value = '';
		setDefaultDatetime();
		updateFilledCount();
		state.page = 1;
		await loadEntries();
	}
})();
