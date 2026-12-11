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
		tbody.querySelectorAll('.qty-input').forEach((input) => {
			const id = Number(input.dataset.id);
			if (state.dirty.has(id)) {
				values.set(id, input.value);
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
			tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state">${empty}</div></td></tr>`;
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
		const value = unsaved.has(product.id)
			? unsaved.get(product.id)
			: App.inputValue(product.quantity);
		const disabled = state.closed ? 'disabled' : '';
		const weeklyBadge = product.repeat === 'weekly'
			? '<span class="badge text-bg-info">Semanal</span>'
			: '';

		return `
			<tr data-id="${product.id}" class="${rowClass}">
				<td>
					<div class="d-flex align-items-center gap-2 flex-wrap">
						<span class="fw-semibold">${App.escapeHtml(product.name)}</span>
						${weeklyBadge}
					</div>
				</td>
				<td class="text-center">
					<span class="badge unit-badge">${product.unit}</span>
				</td>
				<td class="text-end num text-secondary">${App.fmtQty(product.od_quantity)}</td>
				<td>
					<div class="input-group input-group-sm qty-group">
						<input
							type="number"
							inputmode="decimal"
							class="form-control qty-input"
							data-id="${product.id}"
							min="0"
							step="${App.stepFor(product.unit)}"
							value="${value}"
							placeholder="--"
							aria-label="Quantidade atual de ${App.escapeHtml(product.name)}"
							${disabled}
						>
						<span class="input-group-text">${product.unit}</span>
					</div>
				</td>
				<td class="text-end diff-cell">${diffHtml(product)}</td>
				<td class="text-end alert-cell">${App.variationBadge(variation)}</td>
			</tr>
		`;
	}

	function diffHtml(product) {
		const variation = product.variation;
		if (variation.status === 'pending') {
			return '<span class="text-secondary">\u2014</span>';
		}
		if (variation.status === 'first') {
			return '<span class="text-secondary small">Sem historico</span>';
		}
		const diff = variation.diff;
		const sign = diff > 0 ? '+' : diff < 0 ? '\u2212' : '';
		const cls = diff < 0 ? 'text-danger' : diff > 0 ? 'text-warning' : 'text-secondary';
		return `
			<span class="${cls} num fw-semibold">${sign}${App.fmtQty(Math.abs(diff))} ${product.unit}</span>
			<div class="small text-secondary">${sign}${App.fmtPct(variation.pct)}</div>
		`;
	}

	function bindRows() {
		tbody.querySelectorAll('.qty-input').forEach((input) => {
			const id = Number(input.dataset.id);

			input.addEventListener('input', () => {
				input.classList.remove('is-invalid');
				state.dirty.add(id);
				const timer = state.timers.get(id);
				if (timer) {
					clearTimeout(timer);
				}
				state.timers.set(id, setTimeout(() => save(id), 650));
			});

			input.addEventListener('change', () => save(id));

			input.addEventListener('keydown', (event) => {
				if (event.key === 'Enter') {
					event.preventDefault();
					save(id);
					focusNext(input);
				}
			});
		});
	}

	function focusNext(currentInput) {
		const inputs = Array.from(tbody.querySelectorAll('.qty-input'));
		const index = inputs.indexOf(currentInput);
		const next = inputs[index + 1];
		if (next) {
			next.focus();
			next.select();
		}
	}

	function save(id) {
		const previous = state.chains.get(id) || Promise.resolve();
		const next = previous
			.then(() => doSave(id))
			.catch(() => {});
		state.chains.set(id, next);
		return next;
	}

	async function doSave(id) {
		const input = tbody.querySelector(`.qty-input[data-id="${id}"]`);
		if (!input || state.closed) {
			return;
		}

		const raw = input.value.trim();
		let quantity = null;
		if (raw !== '') {
			quantity = Number(raw);
			if (!Number.isFinite(quantity) || quantity < 0) {
				input.classList.add('is-invalid');
				toast('Quantidade invalida. Use um numero maior ou igual a zero.', 'danger');
				return;
			}
		}

		const timer = state.timers.get(id);
		if (timer) {
			clearTimeout(timer);
			state.timers.delete(id);
		}
		state.dirty.delete(id);

		const result = await App.api(`/count/item/${id}`, {
			method: 'PATCH',
			body: { quantity },
		});

		if (!result.ok) {
			state.dirty.add(id);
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
		row.querySelector('.diff-cell').innerHTML = diffHtml(product);
		row.querySelector('.alert-cell').innerHTML = App.variationBadge(product.variation);

		const input = row.querySelector('.qty-input');
		if (input && document.activeElement !== input) {
			input.value = App.inputValue(product.quantity);
		}
	}

	function updateCloseState() {
		const items = products();
		const pending = items.filter((item) => item.quantity === null).length;
		btnOpenClose.disabled = state.closed || items.length === 0;
		confirmClose.disabled = pending > 0 || state.closed;

		const warning = document.getElementById('close-pending-warning');
		if (pending > 0) {
			warning.innerHTML = `<i class="bi bi-exclamation-circle me-1"></i>${pending} produto(s) ainda sem contagem. Preencha todos antes de finalizar.`;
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
