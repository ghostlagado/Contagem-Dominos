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
		weeklySection: document.getElementById('weekly-section'),
		dailyItemsCard: document.getElementById('daily-items-card'),
		weeklyEvolutionCard: document.getElementById('weekly-evolution-card'),
		weeklyHistoryCard: document.getElementById('weekly-history-card'),
		dailyReportLink: document.getElementById('daily-report-link'),
		weeklyLine: document.getElementById('weekly-line-chart'),
		weeklyEntries: document.getElementById('weekly-entries-chart'),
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

	function metricCard(label, value, sub, icon) {
		return `
			<div class="col-6 col-lg-3">
				<div class="card dashboard-metric h-100">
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

	function totalCounted(items) {
		return (items || []).reduce((sum, item) => {
			const value = item.consolidated !== null && item.consolidated !== undefined
				? item.consolidated
				: item.quantity;
			return sum + (Number(value) || 0);
		}, 0);
	}

	function renderMetrics(cards) {
		els.metrics.innerHTML = cards.join('');
	}

	function renderDaily(data) {
		const closing = data.closing;
		const items = data.items || [];
		const entriesCount = data.entries_count || 0;
		const counted = items.reduce((sum, item) => {
			const quantity = Number(item.quantity);
			return sum + (Number.isFinite(quantity) ? quantity : 0);
		}, 0);
		renderMetrics([
			metricCard('Produtos contados', String((data.metrics && data.metrics.products_count) || items.length), 'Itens no fechamento', 'bi-box-seam'),
			metricCard('Entradas', String(entriesCount), 'Movimentacoes registradas', 'bi-box-arrow-in-down'),
			metricCard('Quantidade contada', App.fmtQty(counted), 'Soma das quantidades atuais', 'bi-123'),
			metricCard('Total consolidado', App.fmtQty(totalCounted(items)), 'Inclui gramagem informada', 'bi-calculator'),
		]);
		els.context.innerHTML =
			`<i class="bi bi-calendar-event me-1"></i>${App.formatShortDate(closing.operational_date)} \u00b7 ` +
			`${App.cycleTypeLabel(closing.type)} #${closing.id}`;
		els.dailyReportLink.href = `/relatorios?closing=${closing.id}`;
		renderVariations(data.biggest_variations || []);
		renderUnitSummary(items);
		renderItems(items);
	}

	function renderWeekly(data) {
		const evolution = data.evolution || [];
		const metrics = data.metrics || {};
		const entriesTotal = metrics.entries_total !== undefined ? metrics.entries_total : data.entries_count;
		const productsTotal = evolution.reduce((sum, day) => sum + (day.products_count || 0), 0);
		renderMetrics([
			metricCard('Fechamentos', String(data.closing_history_total || 0), 'No periodo filtrado', 'bi-calendar-check'),
			metricCard('Produtos contados', String(metrics.products_count || productsTotal), 'Registros de produto', 'bi-box-seam'),
			metricCard('Entradas', String(entriesTotal || 0), 'Movimentacoes registradas', 'bi-box-arrow-in-down'),
			metricCard('Dias com movimento', String(evolution.filter((day) => (day.closings_count || 0) > 0 || (day.entries_count || 0) > 0).length), 'Na evolucao diaria', 'bi-calendar3'),
		]);
		els.context.innerHTML =
			`<i class="bi bi-calendar-range me-1"></i>Periodo ${App.formatShortDate(data.period.start)} a ${App.formatShortDate(data.period.end)} \u00b7 ` +
			`${data.closing_history_total} fechamento(s)`;
		els.weeklyLine.innerHTML = lineChart(evolution);
		els.weeklyEntries.innerHTML = barChart(evolution);
		renderVariations(data.biggest_variations || []);
		renderUnitSummary(data.items || []);
		renderEvolution(evolution);
		renderHistory(data);
	}

	function kpiComparisonChart(items) {
		const rows = (items || []).slice(0, 8);
		if (rows.length === 0) {
			return '<div class="chart-empty text-secondary small">Sem produtos para comparar.</div>';
		}
		return `<div class="hbar-chart">${rows.map((item) => {
			const previous = Number(item.od_quantity) || 0;
			const current = Number(item.quantity) || 0;
			const max = Math.max(previous, current, 1);
			return `
				<div class="hbar-row">
					<div class="d-flex justify-content-between small">
						<span class="text-truncate me-2">${App.escapeHtml(item.product_name)}</span>
						<span class="num text-nowrap">${App.fmtQty(previous)} &rarr; ${App.fmtQty(current)} ${item.unit}</span>
					</div>
					<div class="hbar-track"><div class="hbar-fill" style="width:${Math.max(2, (current / max) * 100)}%"></div></div>
				</div>
			`;
		}).join('')}</div>`;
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
			const previous = Number(row.od_quantity);
			const current = Number(consolidated);
			let difference = '\u2014';
			if (Number.isFinite(previous) && Number.isFinite(current)) {
				const diff = current - previous;
				const sign = diff > 0 ? '+' : diff < 0 ? '\u2212' : '';
				difference = `${sign}${App.fmtQty(Math.abs(diff))}`;
			}
			return `
				<tr>
					<td class="fw-semibold">${App.escapeHtml(row.product_name)} <span class="badge unit-badge ms-1">${row.unit}</span></td>
					<td class="text-end num">${App.fmtQty(row.od_quantity)}</td>
					<td class="text-end num">${App.fmtQty(consolidated)}</td>
					<td class="text-end num">${difference}</td>
				</tr>
			`;
		}).join('');
	}

	function renderUnitSummary(items) {
		const groups = {};
		(items || []).forEach((item) => {
			const unit = item.unit || '\u2014';
			if (!groups[unit]) {
				groups[unit] = { unit, count: 0, previous: 0, current: 0 };
			}
			groups[unit].count += 1;
			groups[unit].previous += Number(item.od_quantity) || 0;
			const value = item.consolidated !== null && item.consolidated !== undefined
				? item.consolidated
				: item.quantity;
			groups[unit].current += Number(value) || 0;
		});
		const rows = Object.values(groups);
		els.alertsCount.textContent = String(rows.length);
		if (rows.length === 0) {
			els.alertsBody.innerHTML = '<tr><td colspan="4" class="text-center text-secondary py-3">Sem produtos contabilizados.</td></tr>';
			return;
		}
		els.alertsBody.innerHTML = rows.map((row) => `
			<tr>
				<td><span class="badge unit-badge">${row.unit}</span></td>
				<td class="text-end num">${row.count}</td>
				<td class="text-end num">${App.fmtQty(row.previous)}</td>
				<td class="text-end num fw-semibold">${App.fmtQty(row.current)}</td>
			</tr>
		`).join('');
	}

	function renderItems(items) {
		if (items.length === 0) {
			els.itemsBody.innerHTML = '<tr><td colspan="7" class="text-center text-secondary py-3">Nenhum produto encontrado para os filtros.</td></tr>';
			return;
		}
		els.itemsBody.innerHTML = items.map((item) => {
			const has = (value) => value !== null && value !== undefined;
			const entries = item.entries_quantity ? `+${App.fmtQty(item.entries_quantity)}` : '\u2014';
			const available = !has(item.available_quantity)
				? App.fmtQty(item.od_quantity)
				: App.fmtQty(item.available_quantity);
			const balance = has(item.physical_balance)
				? item.physical_balance
				: (has(item.consolidated) ? item.consolidated : item.quantity);
			return `
				<tr>
					<td class="fw-semibold">${App.escapeHtml(item.product_name)}</td>
					<td class="text-center"><span class="badge unit-badge">${item.unit}</span></td>
					<td class="text-end num text-secondary">${App.fmtQty(item.od_quantity)}</td>
					<td class="text-end num text-primary">${entries}</td>
					<td class="text-end num">${available}</td>
					<td class="text-end num fw-semibold">${App.fmtQty(item.quantity)}</td>
					<td class="text-end num">${App.fmtQty(balance)}</td>
				</tr>
			`;
		}).join('');
	}

	function renderEvolution(evolution) {
		if (evolution.length === 0) {
			els.evolutionBody.innerHTML = '<tr><td colspan="4" class="text-center text-secondary py-3">Sem dados no periodo.</td></tr>';
			return;
		}
		els.evolutionBody.innerHTML = evolution.map((day) => `
			<tr>
				<td class="fw-semibold">${App.formatShortDate(day.date)}</td>
				<td class="text-end num">${day.closings_count}</td>
				<td class="text-end num">${day.products_count}</td>
				<td class="text-end num">${day.entries_count ? `${day.entries_count} (+${App.fmtQty(day.entries_quantity)})` : '\u2014'}</td>
			</tr>
		`).join('');
	}

	function renderHistory(data) {
		const rows = data.closing_history || [];
		els.historyInfo.textContent = `Pagina ${data.page} de ${data.pages} \u00b7 ${data.closing_history_total} fechamento(s)`;
		els.historyPrev.disabled = data.page <= 1;
		els.historyNext.disabled = data.page >= data.pages;
		if (rows.length === 0) {
			els.historyBody.innerHTML = '<tr><td colspan="5" class="text-center text-secondary py-3">Nenhum fechamento no periodo.</td></tr>';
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

	function lineChart(evolution) {
		const points = evolution
			.map((day, index) => ({ index, date: day.date, value: day.entries_quantity }))
			.filter((point) => point.value !== null && point.value !== undefined);
		if (points.length === 0) {
			return chartEmpty('Sem entradas registradas no periodo.');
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
			<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Entradas ao longo do periodo">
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
