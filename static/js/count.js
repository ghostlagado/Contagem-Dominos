(() => {
	'use strict';

	const state = {
		data: null,
		cycle: null,
		search: '',
		dirty: new Set(),
		timers: new Map(),
		chains: new Map(),
		inputs: new Map(),
		pendingLive: false,
		opening: false,
		closing: false,
	};

	const tbody = document.getElementById('products-body');
	const cards = document.getElementById('products-cards');
	const searchInput = document.getElementById('search');
	const btnOpenCycle = document.getElementById('btn-open-cycle');
	const btnOpenClose = document.getElementById('btn-open-close');
	const confirmClose = document.getElementById('confirm-close');
	const openButtons = Array.from(document.querySelectorAll('.js-open-cycle'));
	const noCycleCard = document.getElementById('no-cycle-card');
	const countCard = document.getElementById('count-card');
	const statsRow = document.getElementById('stats-row');
	const closedAlert = document.getElementById('closed-alert');
	const reportLink = document.getElementById('report-link');
	const weeklyNote = document.getElementById('weekly-note');
	const ordersCard = document.getElementById('orders-card');
	const ordersInput = document.getElementById('orders-quantity');
	const ordersSave = document.getElementById('orders-save');
	const ordersHint = document.getElementById('orders-hint');
	const toast = App.toast;

	let closeModal = null;
	let liveTimer = null;

	document.addEventListener('DOMContentLoaded', () => {
		closeModal = new bootstrap.Modal(document.getElementById('closeModal'));
		searchInput.addEventListener('input', () => {
			state.search = searchInput.value.trim().toLowerCase();
			renderProducts(true);
		});
		confirmClose.addEventListener('click', closeDay);
		btnOpenCycle.addEventListener('click', openCycle);
		openButtons.forEach((button) => button.addEventListener('click', openCycle));
		window.addEventListener('beforeunload', (event) => {
			if (state.dirty.size > 0) {
				event.preventDefault();
				event.returnValue = '';
			}
		});
		document.getElementById('closeModal').addEventListener('show.bs.modal', updateCloseState);
		ordersSave.addEventListener('click', saveOrders);
		ordersInput.addEventListener('keydown', (event) => {
			if (event.key === 'Enter') {
				event.preventDefault();
				saveOrders();
			}
		});
		App.live.onScopes(['count', 'calc', 'stock'], scheduleLiveLoad);
		load();
	});

	function scheduleLiveLoad() {
		if (!state.data) {
			return;
		}
		if (state.dirty.size > 0 || state.opening || state.closing) {
			state.pendingLive = true;
			return;
		}
		clearTimeout(liveTimer);
		liveTimer = setTimeout(() => load({ silent: true }), 250);
	}

	async function load(options = {}) {
		const preserve = Boolean(options.preserve) && state.dirty.size > 0;
		const unsaved = preserve ? captureUnsaved() : new Map();
		const focusedKey = focusedInputKey();

		const result = await App.api('/count');
		if (!result.ok) {
			if (!options.silent) {
				toast(result.message || 'Falha ao carregar a contagem.', 'danger');
			}
			return;
		}

		state.data = result.data;
		state.cycle = result.data.cycle || null;
		if (!state.cycle) {
			state.dirty.clear();
			state.timers.forEach((timer) => clearTimeout(timer));
			state.timers.clear();
		}

		renderHeader();
		renderStats();
		renderOrders();
		renderProducts(false, preserve ? unsaved : new Map());
		updateCloseState();

		if (state.pendingLive && state.dirty.size === 0) {
			state.pendingLive = false;
		}
		restoreFocus(focusedKey);
	}

	function focusedInputKey() {
		const active = document.activeElement;
		if (!active || !active.dataset || !active.dataset.id || !active.dataset.field) {
			return null;
		}
		return `${active.dataset.id}:${active.dataset.field}`;
	}

	function restoreFocus(key) {
		if (!key) {
			return;
		}
		const [id, field] = key.split(':');
		const selector = field === 'quantity' ? '.qty-input' : '.grams-input';
		const inputs = Array.from(document.querySelectorAll(`${selector}[data-id="${id}"]`));
		const input = inputs.find((item) => item.getClientRects().length > 0) || inputs[0];
		if (input && !input.disabled) {
			input.focus();
			const end = input.value.length;
			input.setSelectionRange?.(end, end);
		}
	}

	function products() {
		return (state.data && state.data.products) || [];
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
		const cycle = data.cycle;

		document.getElementById('date-info').textContent =
			`${App.capitalize(App.formatLongDate(data.date))} \u00b7 ${data.weekday}`;

		const typeBadge = document.getElementById('cycle-type-badge');
		typeBadge.classList.toggle('d-none', !cycle);
		if (cycle) {
			typeBadge.textContent = `Ciclo ${App.cycleTypeLabel(cycle.type)}`;
		}

		const statusChip = document.getElementById('status-chip');
		statusChip.textContent = cycle
			? `Fechamento #${cycle.id} aberto`
			: 'Sem contagem aberta';
		statusChip.className = `badge ${cycle ? 'badge-soft-success' : 'badge-soft-secondary'}`;

		noCycleCard.classList.toggle('d-none', Boolean(cycle));
		countCard.classList.toggle('d-none', !cycle);
		statsRow.classList.toggle('d-none', !cycle);
		if (ordersCard) {
			ordersCard.classList.toggle('d-none', !cycle);
		}
		btnOpenCycle.classList.toggle('d-none', Boolean(cycle));
		btnOpenClose.classList.toggle('d-none', !cycle);

		const nextWeekly = data.next_type === 'weekly';
		const openLabel = `<i class="bi bi-play-fill me-1"></i>Abrir contagem ${nextWeekly ? 'semanal' : 'diaria'}`;
		btnOpenCycle.innerHTML = openLabel;
		openButtons.forEach((button) => {
			button.innerHTML = openLabel;
		});

		const hint = document.getElementById('no-cycle-hint');
		if (!cycle) {
			if (nextWeekly) {
				hint.textContent =
					'Contagem de domingo: inclui os produtos diarios e os semanais.';
			} else if (data.is_sunday && !data.weekly_available) {
				hint.textContent =
					'Contagem diaria: os produtos semanais ja foram contabilizados no fechamento semanal de hoje.';
			} else {
				hint.textContent =
					'Abra uma nova contagem para registrar as quantidades do ciclo atual.';
			}
		}

		renderLastClosing();
		renderWeeklyNote();
		renderToleranceHint();
	}

	function renderLastClosing() {
		const last = state.data && state.data.last_closing;
		const show = !state.cycle && Boolean(last);
		closedAlert.classList.toggle('d-none', !show);
		closedAlert.classList.toggle('d-flex', show);
		if (!show) {
			return;
		}
		document.getElementById('last-closing-text').innerHTML =
			`Ultimo fechamento: <strong>${App.formatShortDate(last.operational_date)}</strong>` +
			` \u00b7 ${App.cycleTypeLabel(last.type)} #${last.id}` +
			` \u00b7 finalizado em ${App.formatDateTime(last.finished_at)}` +
			` \u00b7 ${last.products_count} produto(s).`;
		if (reportLink) {
			reportLink.href = `/relatorios?closing=${last.id}`;
		}
	}

	function renderWeeklyNote() {
		const data = state.data;
		const cycle = state.cycle;
		weeklyNote.classList.add('d-none');
		weeklyNote.classList.remove('d-flex');

		if (cycle && cycle.type === 'weekly') {
			weeklyNote.innerHTML = `<i class="bi bi-calendar-check me-1"></i>Contagem semanal de domingo: os produtos semanais estao incluidos neste ciclo.`;
			weeklyNote.classList.remove('d-none');
			weeklyNote.classList.add('d-flex');
			return;
		}

		if (!data.hidden_weekly) {
			return;
		}

		let message = '';
		if (!cycle) {
			if (data.is_sunday && !data.weekly_available) {
				message = `${data.hidden_weekly} produto(s) semanal(is) ja foram contabilizados no fechamento semanal de hoje.`;
			} else if (data.is_sunday) {
				message = `Ao abrir a contagem semanal, ${data.hidden_weekly} produto(s) semanal(is) serao incluidos.`;
			} else {
				message = `${data.hidden_weekly} produto(s) semanal(is) ficam ocultos ate domingo e nao participam deste fechamento.`;
			}
		} else if (data.is_sunday) {
			message = `${data.hidden_weekly} produto(s) semanal(is) ja foram contabilizados no fechamento semanal de hoje; este ciclo diario inclui apenas os diarios.`;
		} else {
			message = `${data.hidden_weekly} produto(s) semanal(is) ficam ocultos ate domingo e nao participam deste fechamento.`;
		}

		weeklyNote.innerHTML = `<i class="bi bi-calendar-week me-1"></i>${message}`;
		weeklyNote.classList.remove('d-none');
		weeklyNote.classList.add('d-flex');
	}

	function renderOrders() {
		const data = state.data;
		if (!data) {
			return;
		}
		if (document.activeElement !== ordersInput) {
			ordersInput.value = App.inputValue(data.orders_quantity);
		}
		ordersInput.disabled = !state.cycle;
		ordersSave.disabled = !state.cycle;
		if (data.orders_quantity !== null && data.orders_quantity !== undefined) {
			ordersHint.innerHTML =
				`<i class="bi bi-check-circle me-1"></i>${data.orders_quantity} pedido(s) informados: consumo esperado = pedidos x referencia de consumo por pedido de cada produto.`;
		} else {
			ordersHint.innerHTML =
				'<i class="bi bi-info-circle me-1"></i>Sem pedidos informados: o consumo esperado fica indisponivel e nao ha classificacao de desperdicio ou sobra.';
		}
	}

	async function saveOrders() {
		if (!state.cycle) {
			return;
		}
		const raw = ordersInput.value.trim();
		let orders = null;
		if (raw !== '') {
			orders = Number(raw);
			if (!Number.isFinite(orders) || orders < 0 || !Number.isInteger(orders)) {
				toast('Informe a quantidade de pedidos como numero inteiro nao negativo.', 'warning');
				ordersInput.classList.add('is-invalid');
				return;
			}
		}
		ordersInput.classList.remove('is-invalid');
		ordersSave.disabled = true;
		ordersSave.querySelector('.spinner-border').classList.remove('d-none');
		const result = await App.api('/count/orders', {
			method: 'POST',
			body: { orders },
		});
		ordersSave.querySelector('.spinner-border').classList.add('d-none');
		ordersSave.disabled = false;
		if (!result.ok) {
			toast(result.message || 'Nao foi possivel registrar os pedidos.', result.status === 409 ? 'warning' : 'danger');
			return;
		}
		await load({ silent: true, preserve: true });
		toast('Quantidade de pedidos registrada.', 'success');
	}

	function availabilityHtml(product) {
		const entries = Number(product.entries_quantity || 0);
		const base = App.fmtQty(product.od_quantity);
		if (entries > 0) {
			return `<span>${base}</span><div class="small text-primary">+ ${App.fmtQty(entries)} entrada(s) = disponivel ${App.fmtQty(product.available_quantity)}</div>`;
		}
		return base;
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
			return `${unit}: desperdicio &gt; ${App.fmtPct(limits.waste_pct)} do esperado &middot; sobra &gt; ${App.fmtPct(limits.surplus_pct)} do esperado &middot; min. ${App.fmtQty(limits.min_diff)}`;
		});
		document.getElementById('tolerance-hint').innerHTML =
			`<i class="bi bi-sliders me-1"></i>Alerta sobre o consumo esperado \u2014 ${parts.join(' | ')} ` +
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
		if (!state.cycle) {
			progressChip.textContent = 'Aguardando abertura';
			progressChip.className = 'badge badge-soft-secondary';
			return;
		}
		progressChip.textContent = `${counted}/${items.length} contados`;
		progressChip.className = `badge ${pending === 0 && items.length > 0 ? 'badge-soft-success' : 'badge-soft-secondary'}`;
	}

	/* Le os valores ainda nao salvos preservando a ultima edicao do operador. */
	function captureUnsaved() {
		const values = new Map();
		state.dirty.forEach((key) => {
			const input = state.inputs.get(key);
			if (input && input.isConnected) {
				values.set(key, input.value);
				return;
			}
			const [id, field] = key.split(':');
			const selector = field === 'quantity' ? '.qty-input' : '.grams-input';
			const found = document.querySelector(`${selector}[data-id="${id}"]`);
			if (found) {
				values.set(key, found.value);
			}
		});
		return values;
	}

	function renderProducts(restoreUnsaved = false, restoreMap = null) {
		if (!state.data) {
			return;
		}
		if (!state.cycle) {
			tbody.innerHTML = '';
			cards.innerHTML = '';
			return;
		}
		const unsaved = restoreMap || (restoreUnsaved ? captureUnsaved() : new Map());
		const list = filteredProducts();

		if (list.length === 0) {
			const empty = products().length === 0
				? `<i class="bi bi-inbox"></i>Nenhum produto ${state.cycle.type === 'weekly' ? 'elegivel' : 'diario'} neste ciclo. <a href="/produtos">Cadastre produtos</a>.`
				: '<i class="bi bi-search"></i>Nenhum produto encontrado para esta busca.';
			tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state">${empty}</div></td></tr>`;
			cards.innerHTML = `<div class="empty-state">${empty}</div>`;
			return;
		}

		tbody.innerHTML = list.map((product) => rowHtml(product, unsaved)).join('');
		cards.innerHTML = list.map((product) => cardHtml(product, unsaved)).join('');
		bindInputs();
	}

	function quantityValueFor(product, field, unsaved) {
		const key = `${product.id}:${field}`;
		if (unsaved.has(key)) {
			return unsaved.get(key);
		}
		return App.inputValue(field === 'quantity' ? product.quantity : product.grams);
	}

	function fieldInput(product, field, inputId, unsaved) {
		const value = quantityValueFor(product, field, unsaved);
		const disabled = state.cycle ? '' : 'disabled';
		const isQuantity = field === 'quantity';
		const idAttr = inputId ? `id="${inputId}"` : '';
		return `
			<input
				type="number"
				inputmode="decimal"
				class="form-control ${isQuantity ? 'qty-input' : 'grams-input'}"
				${idAttr}
				data-id="${product.id}"
				data-field="${field}"
				min="0"
				step="${isQuantity ? App.stepFor(product.unit) : '0.001'}"
				value="${value}"
				placeholder="${isQuantity ? '--' : '0'}"
				aria-label="${isQuantity ? 'Quantidade' : 'Gramagem'} de ${App.escapeHtml(product.name)}"
				${disabled}
			>
		`;
	}

	function weeklyBadge(product) {
		return product.repeat === 'weekly'
			? '<span class="badge badge-soft-primary">Semanal</span>'
			: '';
	}

	function rowHtml(product, unsaved) {
		const variation = product.variation;
		const rowClass = App.rowClass(variation.status);

		return `
			<tr data-id="${product.id}" class="${rowClass}">
				<td class="product-cell" data-label="Produto">
					<div class="d-flex align-items-center gap-2 flex-wrap">
						<span class="fw-semibold">${App.escapeHtml(product.name)}</span>
						${weeklyBadge(product)}
					</div>
				</td>
				<td class="text-center unit-cell" data-label="Un.">
					<span class="badge unit-badge">${product.unit}</span>
				</td>
				<td class="text-end num text-secondary availability-cell" data-label="Anterior">${availabilityHtml(product)}</td>
				<td data-label="KG/UN">
					<div class="input-group input-group-sm qty-group">
						${fieldInput(product, 'quantity', '', unsaved)}
						<span class="input-group-text">${product.unit}</span>
					</div>
				</td>
				<td data-label="GR">
					<div class="input-group input-group-sm grams-group">
						${fieldInput(product, 'grams', '', unsaved)}
						<span class="input-group-text">g</span>
					</div>
				</td>
				<td class="text-end consolidated-cell" data-label="Consolidado">${consolidatedHtml(product)}</td>
				<td class="text-end alert-cell" data-label="Alerta">${App.variationBadge(variation)}</td>
			</tr>
		`;
	}

	/* Card mobile com os mesmos campos e alertas da tabela, sem rolagem lateral. */
	function cardHtml(product, unsaved) {
		const variation = product.variation;
		const rowClass = App.rowClass(variation.status);

		return `
			<div class="product-card ${rowClass}" data-id="${product.id}">
				<div class="product-card__head">
					<div class="product-card__name">
						${App.escapeHtml(product.name)}
						<span class="badge unit-badge">${product.unit}</span>
						${weeklyBadge(product)}
					</div>
				</div>
				<div class="product-card__prev">
					<span>Quantidade anterior</span>
					<strong class="num availability-cell">${availabilityHtml(product)} ${product.unit}</strong>
				</div>
				<div class="product-card__fields">
					<div>
						<label class="form-label small mb-1" for="qty-card-${product.id}">Quantidade (${product.unit})</label>
						<div class="input-group input-group-sm qty-group">
							${fieldInput(product, 'quantity', `qty-card-${product.id}`, unsaved)}
							<span class="input-group-text">${product.unit}</span>
						</div>
					</div>
					<div>
						<label class="form-label small mb-1" for="gr-card-${product.id}">Gramagem (g)</label>
						<div class="input-group input-group-sm grams-group">
							${fieldInput(product, 'grams', `gr-card-${product.id}`, unsaved)}
							<span class="input-group-text">g</span>
						</div>
					</div>
				</div>
				<div class="product-card__foot">
					<div class="consolidated-cell">${consolidatedHtml(product)}</div>
					<div class="alert-cell">${App.variationBadge(variation)}</div>
				</div>
			</div>
		`;
	}

	function analysisLines(product) {
		const unit = product.unit;
		const lines = [];
		const hasValue = (value) => value !== null && value !== undefined;
		const status = product.variation.status;

		if (status === 'pending') {
			lines.push('<div class="diff-aux text-secondary">Informe a quantidade para calcular o consumo</div>');
			return lines;
		}
		if (status === 'first') {
			lines.push('<div class="diff-aux text-secondary">1a contagem: sem base para comparar</div>');
			return lines;
		}

		if (hasValue(product.expected_consumption)) {
			lines.push(
				`<div class="diff-aux text-secondary">Esperado ${App.fmtQty(product.expected_consumption)} &middot; ` +
				`Real ${App.fmtQty(product.real_consumption)} ${unit}</div>`
			);
			const diff = product.variation_quantity;
			if (hasValue(diff)) {
				const pct = App.fmtPct(Math.abs(product.variation_pct));
				if (diff > 0) {
					const cls = status === 'waste' ? 'text-danger fw-semibold' : 'text-warning';
					lines.push(
						`<div class="diff-aux ${cls}">Desperdicio real +${App.fmtQty(diff)} ${unit} &middot; ${pct}</div>`
					);
				} else if (diff < 0) {
					const cls = status === 'surplus' ? 'text-warning fw-semibold' : 'text-success';
					lines.push(
						`<div class="diff-aux ${cls}">Sobra operacional ${App.fmtQty(Math.abs(diff))} ${unit} &middot; ${pct}</div>`
					);
				} else {
					lines.push('<div class="diff-aux text-success">Variacao 0: consumo igual ao esperado</div>');
				}
			}
			if (hasValue(product.expected_final_balance)) {
				lines.push(
					`<div class="diff-aux text-secondary">Saldo esperado ${App.fmtQty(product.expected_final_balance)} ${unit}</div>`
				);
			}
		} else if (status === 'no_orders') {
			lines.push(
				`<div class="diff-aux text-secondary">Real ${App.fmtQty(product.real_consumption)} ${unit} &middot; sem pedidos para calcular o esperado</div>`
			);
		} else if (status === 'missing_reference') {
			lines.push(
				`<div class="diff-aux text-secondary">Real ${App.fmtQty(product.real_consumption)} ${unit} &middot; produto sem referencia por pedido</div>`
			);
		}
		return lines;
	}

	function consolidatedHtml(product) {
		if (product.consolidated === null || product.consolidated === undefined) {
			return `<span class="text-secondary">\u2014</span>${analysisLines(product).join('')}`;
		}
		const lines = analysisLines(product).join('');
		return `<span class="total">Saldo final ${App.fmtQty(product.consolidated)} ${product.unit}</span>${lines}`;
	}

	function bindInputs() {
		document
			.querySelectorAll('#products-body .qty-input, #products-body .grams-input, #products-cards .qty-input, #products-cards .grams-input')
			.forEach(bindInput);
	}

	function bindInput(input) {
		const id = Number(input.dataset.id);
		const field = input.dataset.field;
		const key = `${id}:${field}`;

		if (state.dirty.has(key)) {
			state.inputs.set(key, input);
		}

		input.addEventListener('input', () => {
			input.classList.remove('is-invalid');
			state.dirty.add(key);
			state.inputs.set(key, input);
			mirrorInput(input, input.value);
			const timer = state.timers.get(key);
			if (timer) {
				clearTimeout(timer);
			}
			state.timers.set(key, setTimeout(() => save(id, field, input), 650));
		});

		input.addEventListener('change', () => save(id, field, input));

		input.addEventListener('keydown', (event) => {
			if (event.key === 'Enter') {
				event.preventDefault();
				save(id, field, input);
				focusNext(input);
			}
		});
	}

	/* Mantem o campo equivalente da outra visualizacao com o mesmo valor. */
	function mirrorInput(source, value) {
		const id = source.dataset.id;
		const selector = source.dataset.field === 'quantity' ? '.qty-input' : '.grams-input';
		document.querySelectorAll(`${selector}[data-id="${id}"]`).forEach((input) => {
			if (input !== source && document.activeElement !== input) {
				input.value = value;
			}
		});
	}

	function focusNext(currentInput) {
		const scope = currentInput.closest('#products-cards') || tbody;
		const inputs = Array.from(scope.querySelectorAll('.qty-input, .grams-input'));
		const next = inputs[inputs.indexOf(currentInput) + 1];
		if (next) {
			next.focus();
			next.select();
		}
	}

	function save(id, field, input = null) {
		const key = `${id}:${field}`;
		const previous = state.chains.get(key) || Promise.resolve();
		const next = previous
			.then(() => doSave(id, field, input))
			.catch(() => {});
		state.chains.set(key, next);
		return next;
	}

	function findInput(id, field) {
		const key = `${id}:${field}`;
		const known = state.inputs.get(key);
		if (known && known.isConnected) {
			return known;
		}
		const selector = field === 'quantity' ? '.qty-input' : '.grams-input';
		return document.querySelector(`${selector}[data-id="${id}"]`);
	}

	async function doSave(id, field, sourceInput = null) {
		const input = sourceInput || findInput(id, field);
		if (!input || !state.cycle) {
			return;
		}

		if (navigator.onLine === false) {
			input.classList.add('is-invalid');
			toast('Sem conexao. O valor nao foi salvo; reconecte e tente novamente.', 'warning');
			return;
		}

		const raw = input.value.trim();
		let value = null;
		if (raw !== '') {
			value = Number(raw);
			if (!Number.isFinite(value) || value < 0) {
				input.classList.add('is-invalid');
				toast(
					field === 'grams'
						? 'Gramagem invalida. Informe um valor maior ou igual a zero.'
						: 'Quantidade invalida. Informe um numero maior ou igual a zero.',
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
				await load({ preserve: true, silent: true });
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

		if (state.pendingLive && state.dirty.size === 0) {
			state.pendingLive = false;
			await load({ silent: true });
		}
	}

	/* Reflete a resposta do servidor na tabela (desktop) e no card (mobile). */
	function updateRow(product) {
		document
			.querySelectorAll(`#products-body tr[data-id="${product.id}"], #products-cards .product-card[data-id="${product.id}"]`)
			.forEach((node) => {
				const rowClass = App.rowClass(product.variation.status);
				node.classList.toggle('row-waste', rowClass === 'row-waste');
				node.classList.toggle('row-surplus', rowClass === 'row-surplus');

				const consolidated = node.querySelector('.consolidated-cell');
				if (consolidated) {
					consolidated.innerHTML = consolidatedHtml(product);
				}
				const alert = node.querySelector('.alert-cell');
				if (alert) {
					alert.innerHTML = App.variationBadge(product.variation);
				}
				const availability = node.querySelector('.availability-cell');
				if (availability) {
					availability.innerHTML = node.classList.contains('product-card__prev')
						? `${availabilityHtml(product)} ${product.unit}`
						: availabilityHtml(product);
				}

				const quantityInput = node.querySelector('.qty-input');
				if (
					quantityInput
					&& document.activeElement !== quantityInput
					&& !state.dirty.has(`${product.id}:quantity`)
				) {
					quantityInput.value = App.inputValue(product.quantity);
				}
				const gramsInput = node.querySelector('.grams-input');
				if (
					gramsInput
					&& document.activeElement !== gramsInput
					&& !state.dirty.has(`${product.id}:grams`)
				) {
					gramsInput.value = App.inputValue(product.grams);
				}
			});
	}

	function updateCloseState() {
		const items = products();
		const pending = items.filter((item) => item.quantity === null).length;
		const offline = navigator.onLine === false;
		const canClose = Boolean(state.cycle) && pending === 0 && !state.closing && !offline;

		btnOpenClose.disabled = !canClose;
		confirmClose.disabled = !canClose;

		const warning = document.getElementById('close-pending-warning');
		if (pending > 0) {
			warning.innerHTML = `<i class="bi bi-exclamation-circle me-1"></i>${pending} produto(s) ainda sem quantidade principal. Preencha todos antes de finalizar.`;
			warning.classList.remove('d-none');
		} else {
			warning.classList.add('d-none');
		}

		const offlineWarning = document.getElementById('close-offline-warning');
		offlineWarning.classList.toggle('d-none', !offline);

		const info = document.getElementById('close-cycle-info');
		if (state.cycle) {
			info.innerHTML =
				`Ciclo <strong>${App.cycleTypeLabel(state.cycle.type).toLowerCase()}</strong> #${state.cycle.id}` +
				` \u00b7 ${App.formatShortDate(state.cycle.operational_date)}` +
				` \u00b7 ${items.length} produto(s) contabilizado(s).`;
		} else {
			info.textContent = 'Nenhuma contagem aberta.';
		}
	}

	function setOpenBusy(busy) {
		state.opening = busy;
		btnOpenCycle.disabled = busy;
		openButtons.forEach((button) => {
			button.disabled = busy;
		});
		if (busy) {
			btnOpenCycle.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Abrindo...';
		}
	}

	async function openCycle() {
		if (state.cycle || state.opening) {
			return;
		}
		if (navigator.onLine === false) {
			toast('Sem conexao. Reconecte para abrir uma nova contagem.', 'warning');
			return;
		}
		setOpenBusy(true);
		const result = await App.api('/count/open', { method: 'POST', body: {} });
		setOpenBusy(false);

		if (!result.ok) {
			toast(result.message || 'Nao foi possivel abrir a contagem.', result.status === 409 ? 'warning' : 'danger');
		} else {
			toast(`Contagem ${App.cycleTypeLabel(result.data.cycle.type).toLowerCase()} aberta.`, 'success');
		}
		await load({ silent: true });
	}

	async function closeDay() {
		if (!state.cycle || state.closing) {
			return;
		}
		if (navigator.onLine === false) {
			toast('Sem conexao. Reconecte para finalizar o dia.', 'warning');
			return;
		}
		state.closing = true;
		updateCloseState();
		const spinner = confirmClose.querySelector('.spinner-border');
		spinner.classList.remove('d-none');

		const result = await App.api('/count/close', {
			method: 'POST',
			body: { confirm: true },
		});

		state.closing = false;
		spinner.classList.add('d-none');

		if (!result.ok) {
			if (result.status === 409) {
				toast(result.message, 'warning');
				await load({ preserve: true, silent: true });
			} else {
				toast(result.message || 'Nao foi possivel finalizar o dia.', 'danger');
				updateCloseState();
			}
			return;
		}

		const closing = result.data.closing;
		toast(
			`Fechamento ${App.cycleTypeLabel(closing.type).toLowerCase()} finalizado. Historico registrado.`,
			'success',
			6000
		);
		if (closeModal) {
			closeModal.hide();
		}
		state.search = '';
		searchInput.value = '';
		await load({ silent: true });
	}
})();