(() => {
	'use strict';

	const state = {
		closings: [],
		currentId: null,
	};

	const select = document.getElementById('closing-select');
	const exportLink = document.getElementById('export-csv');
	const exportPulseLink = document.getElementById('export-pulse-csv');
	const printButton = document.getElementById('print-report');
	const emptyBox = document.getElementById('report-empty');
	const reportCard = document.getElementById('report-card');
	const rows = document.getElementById('report-rows');

	document.addEventListener('DOMContentLoaded', () => {
		select.addEventListener('change', () => {
			const id = Number(select.value);
			if (id) {
				loadReport(id);
			}
		});
		printButton.addEventListener('click', () => window.print());
		App.live.onScopes(['history', 'reports'], refresh);
		loadClosings();
	});

	async function refresh() {
		if (!state.currentId) {
			loadClosings();
			return;
		}
		const selectedId = state.currentId;
		await loadClosings(selectedId);
	}

	function setEmpty(message, withSpinner = false) {
		reportCard.classList.add('d-none');
		emptyBox.classList.remove('d-none');
		emptyBox.innerHTML = `<div class="empty-state">${withSpinner ? '<span class="spinner-border spinner-border-sm me-2"></span>' : '<i class="bi bi-file-earmark-x"></i>'}${message}</div>`;
	}

	async function loadClosings(preferredId = null) {
		const result = await App.api('/history');
		if (!result.ok) {
			setEmpty(App.escapeHtml(result.message || 'Falha ao carregar os fechamentos.'));
			return;
		}

		state.closings = result.data || [];
		if (state.closings.length === 0) {
			state.currentId = null;
			select.innerHTML = '<option value="">Nenhum fechamento</option>';
			exportLink.classList.add('disabled');
			exportLink.setAttribute('aria-disabled', 'true');
			exportPulseLink.classList.add('disabled');
			exportPulseLink.setAttribute('aria-disabled', 'true');
			printButton.disabled = true;
			setEmpty('Nenhum fechamento registrado. Finalize uma contagem para gerar o relatorio.');
			return;
		}

		select.innerHTML = state.closings.map((closing) => `
			<option value="${closing.id}">
				${App.formatShortDate(closing.operational_date)} \u00b7 ${App.cycleTypeLabel(closing.type)} #${closing.id} \u00b7 ${closing.products_count} produto(s)
			</option>
		`).join('');

		const params = new URLSearchParams(window.location.search);
		const requested = Number(params.get('closing'));
		const initial = state.closings.find((closing) =>
			closing.id === (preferredId || requested)
		) || state.closings[0];
		select.value = String(initial.id);
		loadReport(initial.id);
	}

	async function loadReport(id) {
		state.currentId = id;
		setEmpty('Carregando relatorio...', true);
		exportLink.classList.remove('disabled');
		exportLink.removeAttribute('aria-disabled');
		exportLink.href = `/reports/${id}/csv`;
		exportPulseLink.classList.remove('disabled');
		exportPulseLink.removeAttribute('aria-disabled');
		exportPulseLink.href = `/reports/${id}/pulse.csv`;
		printButton.disabled = true;

		const result = await App.api(`/reports/${id}`);
		if (!result.ok) {
			setEmpty(App.escapeHtml(result.message || 'Falha ao carregar o relatorio.'));
			return;
		}

		const { closing, rows: reportRows } = result.data;
		document.getElementById('report-date').textContent =
			`${App.formatShortDate(closing.operational_date)} \u00b7 Contagem ${App.cycleTypeLabel(closing.type).toLowerCase()} #${closing.id}`;
		document.getElementById('report-meta').textContent =
			`Aberto em ${App.formatDateTime(closing.started_at)} \u00b7 Finalizado em ${App.formatDateTime(closing.finished_at)} \u00b7 ` +
			`${closing.products_count} produto(s) \u00b7 ${closing.waste_count} desperdicio(s), ${closing.surplus_count} sobra(s)`;

		rows.innerHTML = reportRows.map((row) => {
			const diff = row.difference;
			let diffBadge = App.variationBadge({ status: row.classification, pct: row.difference_pct });
			if (diff === null || diff === undefined) {
				diffBadge = '<span class="text-secondary small">-</span>';
			}
			const grams = row.grams === null || row.grams === undefined
				? '<span class="text-secondary">\u2014</span>'
				: App.fmtQty(row.grams);
			return `
				<tr>
					<td class="fw-semibold">${App.escapeHtml(row.product)}</td>
					<td class="text-end num">${App.fmtQty(row.od_quantity)}</td>
					<td class="text-end num">${App.fmtQty(row.quantity)}</td>
					<td class="text-end num">${grams}</td>
					<td class="text-end num fw-semibold">${App.fmtQty(row.consolidated)}</td>
					<td class="text-center"><span class="badge unit-badge">${row.unit}</span></td>
					<td class="text-end">${diffBadge}</td>
				</tr>
			`;
		}).join('');

		emptyBox.classList.add('d-none');
		reportCard.classList.remove('d-none');
		printButton.disabled = false;

		const url = new URL(window.location.href);
		url.searchParams.set('closing', String(id));
		window.history.replaceState({}, '', url);
	}
})();
