(() => {
	'use strict';

	const state = {
		view: 'daily',
		page: 1,
		data: null,
		loading: false,
	};

	const els = {
		dailyBtn: document.getElementById('view-daily'),
		weeklyBtn: document.getElementById('view-weekly'),
		form: document.getElementById('dashboard-filters'),
		closingWrap: document.getElementById('filter-closing-wrap'),
		closing: document.getElementById('filter-closing'),
		startWrap: document.getElementById('filter-start-wrap'),
		start: document.getElementById('filter-start'),
		endWrap: document.getElementById('filter-end-wrap'),
		end: document.getElementById('filter-end'),
		type: document.getElementById('filter-type'),
		product: document.getElementById('filter-product'),
		category: document.getElementById('filter-category'),
		clear: document.getElementById('filter-clear'),
		error: document.getElementById('dashboard-error'),
		loading: document.getElementById('dashboard-loading'),
		empty: document.getElementById('dashboard-empty'),
		content: document.getElementById('dashboard-content'),
		context: document.getElementById('dashboard-context'),
		generated: document.getElementById('dashboard-generated'),
		metrics: document.getElementById('dashboard-metrics'),
		dailySection: document.getElementById('daily-section'),
		weeklySection: document.getElementById('weekly-section'),
		dailyItemsCard: document.getElementById('daily-items-card'),
		weeklyEvolutionCard: document.getElementById('weekly-evolution-card'),
		weeklyHistoryCard: document.getElementById('weekly-history-card'),
		dailyReportLink: document.getElementById('daily-report-link'),
		dailyKpi: document.getElementById('daily-kpi-chart'),
		dailyDeviation: document.getElementById('daily-deviation-chart'),
		weeklyLine: document.getElementById('weekly-line-chart'),
		weeklyEntries: document.getElementById('weekly-entries-chart'),
		weeklyDeviation: document.getElementById('weekly-deviation-chart'),
		weeklyDistribution: document.getElementById('weekly-distribution-chart'),
		variationsBody: document.getElementById('variations-body'),
		alertsBody: document.getElementById('alerts-body'),
		alertsCount: document.getElementById('alerts-count'),
		itemsBody: document.getElementById('daily-items-body'),
		evolutionBody: document.getElementById('weekly-evolution-body'),
		historyBody: document.getElementById('weekly-history-body'),
		historyInfo: document.getElementById('weekly-history-info'),
		historyPrev: document.getElementById('history-prev'),
		historyNext: document.getElementById('history-next'),
	};

	document.addEventListener('DOMContentLoaded', () => {
		bindEvents();
		load();
	});

	function bindEvents() {
		els.dailyBtn.addEventListener('click', () => switchView('daily'));
		els.weeklyBtn.addEventListener('click', () => switchView('weekly'));
		els.form.addEventListener('submit', (event) => {
			event.preventDefault();
			state.page = 1;
			load();
		});
		els.closing.addEventListener('change', () => {
			state.page = 1;
			load();
		});
		els.clear.addEventListener('click', () => {
			els.closing.value = '';
			els.start.value = '';
			els.end.value = '';
			els.type.value = 'all';
			els.product.value = '';
			els.category.value = '';
			state.page = 1;
			load();
		});
		els.historyPrev.addEventListener('click', () => {
			if (state.page > 1) {
				state.page -= 1;
				load();
			}
		});
		els.historyNext.addEventListener('click', () => {
			if (state.data && state.page < (state.data.pages || 1)) {
				state.page += 1;
				load();
			}
		});
		App.live.onScopes(['dashboard', 'history', 'stock', 'count'], () => load({ silent: true }));
	}

	function switchView(view) {
		if (state.view === view) {
			return;
		}
		state.view = view;
		state.page = 1;
		els.dailyBtn.classList.toggle('active', view === 'daily');
		els.dailyBtn.classList.toggle('btn-outline-primary', view !== 'daily');
		els.dailyBtn.classList.toggle('btn-primary', view === 'daily');
		els.weeklyBtn.classList.toggle('active', view === 'weekly');
		els.weeklyBtn.classList.toggle('btn-outline-primary', view !== 'weekly');
		els.weeklyBtn.classList.toggle('btn-primary', view === 'weekly');
		syncFilterVisibility();
		load();
	}

	function syncFilterVisibility() {
		const weekly = state.view === 'weekly';
		els.closingWrap.classList.toggle('col-md-6', !weekly);
		els.closingWrap.classList.toggle('col-xl-4', !weekly);
		els.closingWrap.classList.toggle('col-xl-3', weekly);
		els.startWrap.classList.toggle('d-none', !weekly);
		els.endWrap.classList.toggle('d-none', !weekly);
	}

	function buildQuery() {
		const params = new URLSearchParams();
		params.set('view', state.view);
		params.set('page', String(state.page));
		if (state.view === 'daily') {
			if (els.closing.value) {
				params.set('closing_id', els.closing.value);
			}
		} else {
			if (els.start.value) {
				params.set('start', els.start.value);
			}
			if (els.end.value) {
				params.set('end', els.end.value);
			}
		}
		if (els.type.value && els.type.value !== 'all') {
			params.set('type', els.type.value);
		}
		if (els.product.value) {
			params.set('product_id', els.product.value);
		}
		if (els.category.value) {
			params.set('category', els.category.value);
		}
		return params;
	}

	async function load(options = {}) {
		if (state.loading) {
			return;
		}
		state.loading = true;
		els.error.classList.add('d-none');
		if (!options.silent) {
			els.content.classList.add('d-none');
			els.empty.classList.add('d-none');
			els.loading.classList.remove('d-none');
		}
		const result = await App.api(`/dashboard/data?${buildQuery().toString()}`);
		state.loading = false;
		if (!result.ok) {
			els.loading.classList.add('d-none');
			if (options.silent) {
				return;
			}
			els.error.textContent = result.message || 'Nao foi possivel carregar o dashboard.';
			els.error.classList.remove('d-none');
			return;
		}
		state.data = result.data;
		populateFilters(state.data);
		render();
	}

	function populateFilters(data) {
		const products = data.products || [];
		const categories = data.categories || [];
		const currentProduct = els.product.value;
		els.product.innerHTML = '<option value="">Todos os produtos</option>' + products.map((product) =>
			`<option value="${product.id}">${App.escapeHtml(product.name)} (${product.unit})</option>`
		).join('');
		if (products.some((product) => String(product.id) === currentProduct)) {
			els.product.value = currentProduct;
		}

		const currentCategory = els.category.value;
		els.category.innerHTML = '<option value="">Todas</option>' + categories.map((category) =>
			`<option value="${App.escapeHtml(category)}">${App.escapeHtml(category)}</option>`
		).join('');
		if (categories.includes(currentCategory)) {
			els.category.value = currentCategory;
		}

		const closings = data.available_closings || [];
		const currentClosing = els.closing.value;
		els.closing.innerHTML = closings.length === 0
			? '<option value="">Nenhum fechamento</option>'
			: closings.map((closing) => `
				<option value="${closing.id}">
					${App.formatShortDate(closing.operational_date)} \u00b7 ${App.cycleTypeLabel(closing.type)} #${closing.id} \u00b7 ${closing.products_count} produto(s)
				</option>
			`).join('');
		if (state.view === 'daily' && state.data.closing) {
			els.closing.value = String(state.data.closing.id);
		} else if (closings.some((closing) => String(closing.id) === currentClosing)) {
			els.closing.value = currentClosing;
		}

		if (state.view === 'weekly' && data.period) {
			if (!els.start.value) {
				els.start.value = data.period.start;
			}
			if (!els.end.value) {
				els.end.value = data.period.end;
			}
		}
	}

	function hasContent(data) {
		if (data.view === 'daily') {
			return Boolean(data.closing);
		}
		return (data.evolution || []).some((day) => day.closings_count > 0 || day.entries_count > 0);
	}

	function render() {
		const data = state.data;
		if (!data) {
			return;
		}
		els.loading.classList.add('d-none');
		if (!hasContent(data)) {
			els.content.classList.add('d-none');
			els.empty.classList.remove('d-none');
			return;
		}
		els.empty.classList.add('d-none');
		els.content.classList.remove('d-none');

		const weekly = data.view === 'weekly';
		els.dailySection.classList.toggle('d-none', weekly);
		els.weeklySection.classList.toggle('d-none', !weekly);
		els.dailyItemsCard.classList.toggle('d-none', weekly);
		els.weeklyEvolutionCard.classList.toggle('d-none', !weekly);
		els.weeklyHistoryCard.classList.toggle('d-none', !weekly);

		if (weekly) {
			renderWeekly(data);
		} else {
			renderDaily(data);
		}
		els.generated.textContent = data.generated_at
			? `Atualizado em ${App.formatDateTime(data.generated_at)}`
			: '';
	}

	function metricCard(label, value, sub, icon, tone = '') {
		return `
			<div class="col-6 col-lg-4 col-xxl-2">
				<div class="card dashboard-metric ${tone} h-100">
					<div class="card-body">
						<div class="d-flex justify-content-between align-items-start gap-2">
							<div class="small text-secondary text-uppercase fw-semibold">${label}</div>
							<i class="bi ${icon} metric-icon"></i>
						</div>
						<div class="metric-value mt-1">${value}</div>
						${sub ? `<div class="small text-secondary mt-1">${sub}</div>` : ''}
					</div>
				</div>
			</div>
		`;
	}

	function renderMetrics(metrics, entriesValue) {
		const qty = (value) => (value === null || value === undefined ? '\u2014' : App.fmtQty(value));
		const pctText = (value) => (value === null || value === undefined ? null : App.fmtPct(value));
		const deviation = metrics.deviation_abs === null || metrics.deviation_abs === undefined
			? 'Sem base de consumo esperado'
			: (metrics.deviation_abs > 0
				? `Real +${App.fmtQty(metrics.deviation_abs)} acima`
				: metrics.deviation_abs < 0
					? `Real ${App.fmtQty(Math.abs(metrics.deviation_abs))} abaixo`
					: 'Real igual ao esperado') +
				(metrics.deviation_pct === null || metrics.deviation_pct === undefined ? '' : ` (${App.fmtPct(metrics.deviation_pct)})`);
		const wastePct = pctText(metrics.waste_pct);
		const surplusPct = pctText(metrics.surplus_pct);
		els.metrics.innerHTML = [
			metricCard(
				'Produtos contados',
				String(metrics.products_count || 0),
				`${metrics.waste_count || 0} desperdicio(s) excessivo(s) \u00b7 ${metrics.surplus_count || 0} sobra(s) excessiva(s)`,
				'bi-box-seam'
			),
			metricCard('Entradas', qty(entriesValue), 'Movimentacoes registradas', 'bi-box-arrow-in-down'),
			metricCard(
				'Consumo esperado',
				qty(metrics.expected_consumption),
				deviation,
				'bi-bullseye',
				'metric-expected'
			),
			metricCard(
				'Consumo real',
				qty(metrics.real_consumption),
				'Disponivel - saldo final',
				'bi-activity',
				'metric-real'
			),
			metricCard(
				'Sobra operacional',
				qty(metrics.surplus_total),
				surplusPct
					? `${surplusPct} abaixo do esperado \u00b7 ${metrics.estimated_surplus_count || 0} produto(s)`
					: `${metrics.estimated_surplus_count || 0} produto(s) abaixo do esperado`,
				'bi-arrow-up-circle',
				'metric-surplus'
			),
			metricCard(
				'Desperdicio real',
				qty(metrics.waste_total),
				wastePct
					? `${wastePct} acima do esperado \u00b7 ${metrics.estimated_waste_count || 0} produto(s)`
					: `${metrics.estimated_waste_count || 0} produto(s) acima do esperado`,
				'bi-exclamation-octagon',
				'metric-waste'
			),
		].join('');
	}

	function renderDaily(data) {
		const closing = data.closing;
		const entriesCount = data.entries_count || 0;
		renderMetrics(data.metrics, entriesCount);
		els.context.innerHTML =
			`<i class="bi bi-calendar-event me-1"></i>${App.formatShortDate(closing.operational_date)} \u00b7 ` +
			`${App.cycleTypeLabel(closing.type)} #${closing.id} \u00b7 ` +
			(closing.orders_quantity !== null && closing.orders_quantity !== undefined
				? `Pedidos informados: <strong>${closing.orders_quantity}</strong> \u00b7 consumo esperado = pedidos x referencia por pedido`
				: 'Pedidos nao informados: consumo esperado indisponivel');
		els.dailyReportLink.href = `/relatorios?closing=${closing.id}`;

		els.dailyKpi.innerHTML = kpiComparisonChart(data.metrics);
		els.dailyDeviation.innerHTML = deviationChart(data.product_ranking || [], 'Sem variacoes registradas.');
		renderVariations(data.biggest_variations || []);
		renderAlerts(data.alerts || []);
		renderItems(data.items || [], data.orders_quantity);
	}

	function renderWeekly(data) {
		renderMetrics(data.metrics, data.metrics.entries_total);
		els.context.innerHTML =
			`<i class="bi bi-calendar-range me-1"></i>Periodo ${App.formatShortDate(data.period.start)} a ${App.formatShortDate(data.period.end)} \u00b7 ` +
			`${data.metrics.products_count} registro(s) de produto \u00b7 ` +
			`${data.closing_history_total} fechamento(s)`;

		els.weeklyLine.innerHTML = lineChart(data.evolution || []);
		els.weeklyEntries.innerHTML = barChart(data.evolution || []);
		els.weeklyDeviation.innerHTML = deviationChart(data.product_ranking || [], 'Sem desvios no periodo.');
		els.weeklyDistribution.innerHTML = distributionChart(data.surplus_waste_by_product || []);
		renderVariations(data.biggest_variations || []);
		renderAlerts(weeklyAlerts(data));
		renderEvolution(data.evolution || []);
		renderHistory(data);
	}

	function weeklyAlerts(data) {
		return (data.surplus_waste_by_product || [])
			.filter((row) => row.surplus > 0 || row.waste > 0)
			.map((row) => ({
				product_name: row.product_name,
				unit: row.unit,
				expected_consumption: row.expected,
				real_consumption: row.real,
				surplus_quantity: row.surplus,
				waste_quantity: row.waste,
				surplus_estimated: row.surplus,
				waste_estimated: row.waste,
				surplus_pct: row.surplus_pct,
				waste_pct: row.waste_pct,
			}));
	}

	function renderVariations(rows) {
		if (rows.length === 0) {
			els.variationsBody.innerHTML = '<tr><td colspan="4" class="text-center text-secondary py-3">Sem variacoes registradas.</td></tr>';
			return;
		}
		els.variationsBody.innerHTML = rows.map((row) => {
			const consolidated = row.consolidated !== null && row.consolidated !== undefined
				? row.consolidated
				: row.quantity;
			return `
				<tr>
					<td class="fw-semibold">${App.escapeHtml(row.product_name)} <span class="badge unit-badge ms-1">${row.unit}</span></td>
					<td class="text-end num">${App.fmtQty(row.od_quantity)}</td>
					<td class="text-end num">${App.fmtQty(consolidated)}</td>
					<td class="text-end">${App.variationBadge(row.variation || { status: row.classification })}</td>
				</tr>
			`;
		}).join('');
	}

	function renderAlerts(rows) {
		els.alertsCount.textContent = String(rows.length);
		if (rows.length === 0) {
			els.alertsBody.innerHTML = '<tr><td colspan="4" class="text-center text-secondary py-3">Nenhum desperdicio ou sobra acima da tolerancia.</td></tr>';
			return;
		}
		els.alertsBody.innerHTML = rows.map((row) => {
			const has = (value) => value !== null && value !== undefined;
			const surplus = has(row.surplus_quantity) ? row.surplus_quantity : (row.surplus_estimated || 0);
			const waste = has(row.waste_quantity) ? row.waste_quantity : (row.waste_estimated || 0);
			const badges = [];
			if (waste > 0) {
				const pct = row.waste_pct !== null && row.waste_pct !== undefined ? ` \u00b7 ${App.fmtPct(row.waste_pct)}` : '';
				badges.push(`<span class="badge badge-soft-danger">Desperdicio real +${App.fmtQty(waste)} ${row.unit}${pct}</span>`);
			}
			if (surplus > 0) {
				const pct = row.surplus_pct !== null && row.surplus_pct !== undefined ? ` \u00b7 ${App.fmtPct(row.surplus_pct)}` : '';
				badges.push(`<span class="badge badge-soft-warning">Sobra operacional ${App.fmtQty(surplus)} ${row.unit}${pct}</span>`);
			}
			return `
				<tr>
					<td class="fw-semibold">${App.escapeHtml(row.product_name)}</td>
					<td class="text-end num">${App.fmtQty(row.expected_consumption)}</td>
					<td class="text-end num">${App.fmtQty(row.real_consumption)}</td>
					<td class="text-end"><div class="d-flex flex-column align-items-end gap-1">${badges.join('')}</div></td>
				</tr>
			`;
		}).join('');
	}

	function renderItems(items, orders) {
		if (items.length === 0) {
			els.itemsBody.innerHTML = '<tr><td colspan="10" class="text-center text-secondary py-3">Nenhum produto encontrado para os filtros.</td></tr>';
			return;
		}
		els.itemsBody.innerHTML = items.map((item) => {
			const has = (value) => value !== null && value !== undefined;
			const expected = has(item.expected_consumption)
				? `${App.fmtQty(item.expected_consumption)} ${item.unit}`
				: '<span class="text-secondary" title="Sem pedidos ou sem referencia por pedido">\u2014</span>';
			const real = has(item.real_consumption)
				? `${App.fmtQty(item.real_consumption)} ${item.unit}`
				: '<span class="text-secondary">\u2014</span>';
			const status = (item.variation && item.variation.status) || item.classification || 'pending';
			const diff = has(item.variation_quantity) ? item.variation_quantity : item.deviation_abs;
			let variationHtml = '<span class="text-secondary">\u2014</span>';
			if (has(diff)) {
				const pct = has(item.variation_pct) ? Math.abs(item.variation_pct) : item.deviation_pct;
				const pctLabel = has(pct) ? ` (${App.fmtPct(pct)})` : '';
				const sign = diff > 0 ? '+' : diff < 0 ? '\u2212' : '';
				let cls = 'text-secondary';
				let label = 'Variacao 0';
				if (status === 'waste') {
					cls = 'text-danger fw-semibold';
					label = 'Desperdicio';
				} else if (status === 'above_expected') {
					cls = 'text-warning';
					label = 'Acima do esperado';
				} else if (status === 'surplus') {
					cls = 'text-warning fw-semibold';
					label = 'Sobra';
				} else if (status === 'below_expected') {
					cls = 'text-success';
					label = 'Abaixo do esperado';
				} else if (status === 'normal' || diff === 0) {
					cls = 'text-success';
					label = 'Normal';
				}
				variationHtml = `<span class="${cls}">${label} ${sign}${App.fmtQty(Math.abs(diff))} ${item.unit}${pctLabel}</span>`;
			}
			const entries = item.entries_quantity ? `+${App.fmtQty(item.entries_quantity)}` : '\u2014';
			const available = !has(item.available_quantity)
				? App.fmtQty(item.od_quantity)
				: App.fmtQty(item.available_quantity);
			const balance = has(item.physical_balance)
				? item.physical_balance
				: (has(item.consolidated) ? item.consolidated : item.quantity);
			return `
				<tr class="${App.rowClass(status)}">
					<td class="fw-semibold">${App.escapeHtml(item.product_name)}</td>
					<td class="text-center"><span class="badge unit-badge">${item.unit}</span></td>
					<td class="text-end num text-secondary">${App.fmtQty(item.od_quantity)}</td>
					<td class="text-end num text-primary">${entries}</td>
					<td class="text-end num">${available}</td>
					<td class="text-end num fw-semibold">${App.fmtQty(balance)}</td>
					<td class="text-end num">${expected}</td>
					<td class="text-end num">${real}</td>
					<td class="text-end num">${variationHtml}</td>
					<td class="text-end">${App.variationBadge(item.variation || { status })}</td>
				</tr>
			`;
		}).join('');
	}

	function renderEvolution(evolution) {
		els.evolutionBody.innerHTML = evolution.map((day) => `
			<tr>
				<td class="fw-semibold">${App.formatShortDate(day.date)}</td>
				<td class="text-end num">${day.closings_count}</td>
				<td class="text-end num">${day.products_count}</td>
				<td class="text-end num">${day.entries_count ? `${day.entries_count} (+${App.fmtQty(day.entries_quantity)})` : '\u2014'}</td>
				<td class="text-end num">${day.real_consumption === null || day.real_consumption === undefined ? '\u2014' : App.fmtQty(day.real_consumption)}</td>
				<td class="text-end num">${day.expected_consumption === null || day.expected_consumption === undefined ? '\u2014' : App.fmtQty(day.expected_consumption)}</td>
				<td class="text-end num">${day.surplus_total ? App.fmtQty(day.surplus_total) : '\u2014'}</td>
				<td class="text-end num">${day.waste_total ? App.fmtQty(day.waste_total) : '\u2014'}</td>
			</tr>
		`).join('');
	}

	function renderHistory(data) {
		const rows = data.closing_history || [];
		els.historyInfo.textContent = `Pagina ${data.page} de ${data.pages} \u00b7 ${data.closing_history_total} fechamento(s)`;
		els.historyPrev.disabled = data.page <= 1;
		els.historyNext.disabled = data.page >= data.pages;
		if (rows.length === 0) {
			els.historyBody.innerHTML = '<tr><td colspan="8" class="text-center text-secondary py-3">Nenhum fechamento no periodo.</td></tr>';
			return;
		}
		els.historyBody.innerHTML = rows.map((closing) => {
			const metrics = closing.metrics || {};
			const typeBadge = closing.type === 'weekly'
				? '<span class="badge badge-soft-primary">Semanal</span>'
				: '<span class="badge badge-soft-secondary">Diaria</span>';
			return `
				<tr>
					<td class="fw-semibold">${App.formatShortDate(closing.operational_date)} <span class="small text-secondary">#${closing.id}</span></td>
					<td class="text-center">${typeBadge}</td>
					<td class="text-end num">${metrics.products_count || 0}</td>
					<td class="text-end num">${closing.entries_count || 0}</td>
					<td class="text-end num">${metrics.real_consumption === null || metrics.real_consumption === undefined ? '\u2014' : App.fmtQty(metrics.real_consumption)}</td>
					<td class="text-end num">${metrics.surplus_total ? App.fmtQty(metrics.surplus_total) : '\u2014'}</td>
					<td class="text-end num">${metrics.waste_total ? App.fmtQty(metrics.waste_total) : '\u2014'}</td>
					<td class="text-end">
						<a class="btn btn-sm btn-outline-secondary" href="/relatorios?closing=${closing.id}" title="Relatorio">
							<i class="bi bi-file-earmark-text"></i>
						</a>
					</td>
				</tr>
			`;
		}).join('');
	}

	// ---------- graficos SVG sem dependencias externas ----------

	function chartEmpty(message) {
		return `<div class="chart-empty text-secondary small"><i class="bi bi-bar-chart me-1"></i>${App.escapeHtml(message)}</div>`;
	}

	function kpiComparisonChart(metrics) {
		const expected = metrics.expected_consumption;
		const real = metrics.real_consumption;
		if (expected === null || expected === undefined || real === null || real === undefined) {
			return chartEmpty('Informe pedidos ou referencias de consumo para comparar esperado x real.');
		}
		const max = Math.max(expected, real, 1);
		const expectedWidth = Math.max(2, (expected / max) * 100);
		const realWidth = Math.max(2, (real / max) * 100);
		const deviation = real - expected;
		const deviationClass = deviation > 0 ? 'text-danger' : deviation < 0 ? 'text-success' : 'text-secondary';
		const deviationLabel = deviation === 0
			? 'Consumo real igual ao esperado'
			: deviation > 0
				? `+${App.fmtQty(Math.abs(deviation))} acima do consumo esperado (desperdicio)` +
					(metrics.deviation_pct !== null && metrics.deviation_pct !== undefined ? ` (${App.fmtPct(metrics.deviation_pct)})` : '')
				: `\u2212${App.fmtQty(Math.abs(deviation))} abaixo do consumo esperado (sobra operacional)` +
					(metrics.deviation_pct !== null && metrics.deviation_pct !== undefined ? ` (${App.fmtPct(metrics.deviation_pct)})` : '');
		return `
			<div class="kpi-compare">
				<div class="kpi-row">
					<div class="d-flex justify-content-between small mb-1">
						<span class="fw-semibold">Esperado</span>
						<span class="num">${App.fmtQty(expected)}</span>
					</div>
					<div class="kpi-track"><div class="kpi-fill kpi-expected" style="width:${expectedWidth}%"></div></div>
				</div>
				<div class="kpi-row">
					<div class="d-flex justify-content-between small mb-1">
						<span class="fw-semibold">Real</span>
						<span class="num">${App.fmtQty(real)}</span>
					</div>
					<div class="kpi-track"><div class="kpi-fill kpi-real" style="width:${realWidth}%"></div></div>
				</div>
				<div class="small mt-3 ${deviationClass}">
					<i class="bi bi-info-circle me-1"></i>${deviationLabel}
				</div>
			</div>
		`;
	}

	function deviationChart(rows, emptyMessage) {
		if (!rows || rows.length === 0) {
			return chartEmpty(emptyMessage);
		}
		const maxPct = Math.max(...rows.map((row) => Math.abs(row.deviation_pct || 0)), 1);
		const items = rows.slice(0, 8).map((row) => {
			const pct = Math.abs(row.deviation_pct || 0);
			const width = Math.max(2, (pct / maxPct) * 100);
			const tone = (row.deviation_abs || 0) > 0 ? 'bar-waste' : 'bar-surplus';
			const sign = row.deviation_abs > 0 ? '+' : row.deviation_abs < 0 ? '\u2212' : '';
			return `
				<div class="hbar-row">
					<div class="d-flex justify-content-between small">
						<span class="text-truncate me-2">${App.escapeHtml(row.product_name)}</span>
						<span class="num text-nowrap">${sign}${App.fmtQty(Math.abs(row.deviation_abs || 0))} ${row.unit} \u00b7 ${App.fmtPct(pct)}</span>
					</div>
					<div class="hbar-track"><div class="hbar-fill ${tone}" style="width:${width}%"></div></div>
				</div>
			`;
		}).join('');
		return `<div class="hbar-chart">${items}</div>`;
	}

	function distributionChart(rows) {
		const active = (rows || []).filter((row) => (row.surplus || 0) > 0 || (row.waste || 0) > 0);
		if (active.length === 0) {
			return chartEmpty('Nenhuma sobra ou desperdicio estimado no periodo.');
		}
		const max = Math.max(...active.map((row) => (row.surplus || 0) + (row.waste || 0)), 1);
		return `<div class="hbar-chart">${active.map((row) => {
			const surplus = row.surplus || 0;
			const waste = row.waste || 0;
			const surplusPct = (surplus / max) * 100;
			const wastePct = (waste / max) * 100;
			return `
				<div class="hbar-row">
					<div class="d-flex justify-content-between small">
						<span class="text-truncate me-2">${App.escapeHtml(row.product_name)}</span>
						<span class="num text-nowrap">Sobra ${App.fmtQty(surplus)} \u00b7 Desp. ${App.fmtQty(waste)} ${row.unit}</span>
					</div>
					<div class="hbar-stack">
						<div class="hbar-surplus" style="width:${surplusPct}%" title="Sobra ${App.fmtQty(surplus)}"></div>
						<div class="hbar-waste" style="width:${wastePct}%" title="Desperdicio ${App.fmtQty(waste)}"></div>
					</div>
				</div>
			`;
		}).join('')}</div>`;
	}

	function lineChart(evolution) {
		const points = evolution
			.map((day, index) => ({ index, date: day.date, value: day.real_consumption }))
			.filter((point) => point.value !== null && point.value !== undefined);
		if (points.length === 0) {
			return chartEmpty('Sem consumo real registrado no periodo.');
		}
		const width = 640;
		const height = 230;
		const pad = { left: 42, right: 14, top: 16, bottom: 34 };
		const plotW = width - pad.left - pad.right;
		const plotH = height - pad.top - pad.bottom;
		const maxValue = Math.max(...points.map((point) => point.value), 1);
		const total = Math.max(evolution.length - 1, 1);
		const step = evolution.length > 1 ? plotW / total : plotW;
		const coords = points.map((point) => {
			const x = pad.left + (evolution.length > 1 ? point.index * step : plotW / 2);
			const y = pad.top + plotH - (point.value / maxValue) * plotH;
			return { ...point, x, y };
		});
		const path = coords.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
		const area = `${pad.left},${pad.top + plotH} ${path} ${coords[coords.length - 1].x.toFixed(1)},${pad.top + plotH}`;
		const grid = [0, 0.25, 0.5, 0.75, 1].map((ratio) => {
			const y = pad.top + plotH - ratio * plotH;
			const value = maxValue * ratio;
			return `
				<line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}" class="chart-grid-line"></line>
				<text x="${pad.left - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" class="chart-label">${App.fmtQty(value)}</text>
			`;
		}).join('');
		const labelEvery = Math.max(1, Math.ceil(evolution.length / 7));
		const labels = evolution.map((day, index) => {
			if (index % labelEvery !== 0 && index !== evolution.length - 1) {
				return '';
			}
			const x = pad.left + (evolution.length > 1 ? index * step : plotW / 2);
			return `<text x="${x.toFixed(1)}" y="${height - 10}" text-anchor="middle" class="chart-label">${App.formatShortDate(day.date)}</text>`;
		}).join('');
		const dots = coords.map((point) => `
			<circle cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="4" class="chart-dot">
				<title>${App.formatShortDate(point.date)}: ${App.fmtQty(point.value)}</title>
			</circle>
		`).join('');
		return `
			<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Evolucao do consumo diario">
				${grid}
				<polygon points="${area}" class="chart-area"></polygon>
				<polyline points="${path}" class="chart-line"></polyline>
				${dots}
				${labels}
			</svg>
		`;
	}

	function barChart(evolution) {
		const days = evolution.filter((day) => day.entries_count > 0 || (day.entries_quantity || 0) > 0);
		if (days.length === 0) {
			return chartEmpty('Sem entradas registradas no periodo.');
		}
		const width = 520;
		const height = 230;
		const pad = { left: 40, right: 12, top: 16, bottom: 34 };
		const plotW = width - pad.left - pad.right;
		const plotH = height - pad.top - pad.bottom;
		const maxValue = Math.max(...days.map((day) => day.entries_quantity || 0), 1);
		const slot = plotW / days.length;
		const barWidth = Math.max(8, Math.min(34, slot * 0.62));
		const bars = days.map((day, index) => {
			const value = day.entries_quantity || 0;
			const barHeight = Math.max(2, (value / maxValue) * plotH);
			const x = pad.left + index * slot + (slot - barWidth) / 2;
			const y = pad.top + plotH - barHeight;
			return `
				<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barWidth.toFixed(1)}" height="${barHeight.toFixed(1)}" rx="3" class="chart-bar">
					<title>${App.formatShortDate(day.date)}: ${App.fmtQty(value)} (${day.entries_count} entrada(s))</title>
				</rect>
				<text x="${(x + barWidth / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" class="chart-label">${App.formatShortDate(day.date)}</text>
			`;
		}).join('');
		const grid = [0, 0.5, 1].map((ratio) => {
			const y = pad.top + plotH - ratio * plotH;
			return `
				<line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}" class="chart-grid-line"></line>
				<text x="${pad.left - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" class="chart-label">${App.fmtQty(maxValue * ratio)}</text>
			`;
		}).join('');
		return `
			<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Entradas por dia">
				${grid}${bars}
			</svg>
		`;
	}
})();
