(() => {
	'use strict';

	const state = {
		detail: null,
		modal: null,
		canCorrect: document.body.dataset.canCorrect === '1',
		canReports: document.body.dataset.canReports === '1',
	};

	const listEl = document.getElementById('history-list');
	const detailItems = document.getElementById('detail-items');
	const correctionsList = document.getElementById('corrections-list');
	const correctionForm = document.getElementById('correction-form');
	const correctionProduct = document.getElementById('correction-product');
	const correctionQuantity = document.getElementById('correction-quantity');
	const correctionReason = document.getElementById('correction-reason');

	document.addEventListener('DOMContentLoaded', () => {
		state.modal = new bootstrap.Modal(document.getElementById('detailModal'));
		if (correctionForm && document.getElementById('toggle-correction')) {
			document.getElementById('toggle-correction').addEventListener('click', () => {
				correctionForm.classList.toggle('d-none');
			});
			document.getElementById('cancel-correction').addEventListener('click', () => {
				correctionForm.classList.add('d-none');
				correctionForm.reset();
			});
			correctionForm.addEventListener('submit', submitCorrection);
		}
		App.live.onScopes(['history', 'reports'], () => {
			loadList();
			if (state.detail) {
				refreshDetail();
			}
		});
		loadList();
	});

	async function loadList() {
		const result = await App.api('/history');
		if (!result.ok) {
			listEl.innerHTML = `<div class="col-12"><div class="alert alert-danger">${App.escapeHtml(result.message)}</div></div>`;
			return;
		}
		const closings = result.data || [];
		if (closings.length === 0) {
			listEl.innerHTML = `
				<div class="col-12">
					<div class="card"><div class="empty-state">
						<i class="bi bi-clock-history"></i>
						Nenhum fechamento registrado ainda.
						<div class="mt-2 small">Finalize a contagem do dia para criar o primeiro historico.</div>
						<a class="btn btn-primary btn-sm mt-3" href="/">Ir para a contagem</a>
					</div></div>
				</div>`;
			return;
		}

		listEl.innerHTML = closings.map((closing) => cardHtml(closing)).join('');
		listEl.querySelectorAll('[data-detail]').forEach((button) => {
			button.addEventListener('click', () => openDetail(Number(button.dataset.detail)));
		});
	}

	function cardHtml(closing) {
		const typeBadge = closing.type === 'weekly'
			? '<span class="badge badge-soft-primary"><i class="bi bi-calendar-check me-1"></i>Semanal</span>'
			: '<span class="badge badge-soft-secondary"><i class="bi bi-calendar-day me-1"></i>Diaria</span>';
		return `
			<div class="col-md-6 col-xl-4">
				<div class="card h-100 shadow-sm history-card">
					<div class="card-body">
						<div class="d-flex justify-content-between align-items-start gap-2">
							<div>
								<div class="fs-5 fw-bold">${App.formatShortDate(closing.operational_date)}</div>
								<div class="small text-secondary text-capitalize">${App.formatLongDate(closing.operational_date)}</div>
							</div>
							<span class="badge badge-soft-success"><i class="bi bi-lock-fill me-1"></i>Fechado</span>
						</div>
						<div class="d-flex flex-wrap gap-2 mt-2">
							${typeBadge}
							<span class="badge badge-soft-secondary">Fechamento #${closing.id}</span>
						</div>
						<div class="d-flex flex-wrap gap-2 mt-3">
							<span class="badge badge-soft-secondary">${closing.products_count} produto(s)</span>
						</div>
						<div class="small text-secondary mt-3">
							<i class="bi bi-play-circle me-1"></i>Aberto em ${App.formatDateTime(closing.started_at)}
						</div>
						<div class="small text-secondary">
							<i class="bi bi-clock me-1"></i>Finalizado em ${App.formatDateTime(closing.finished_at)}
						</div>
					</div>
					<div class="card-footer bg-body d-flex gap-2">
						<button class="btn btn-sm btn-primary" type="button" data-detail="${closing.id}">
							<i class="bi bi-eye me-1"></i>Detalhes
						</button>
						${state.canReports ? `<a class="btn btn-sm btn-outline-secondary" href="/relatorios?closing=${closing.id}">
							<i class="bi bi-file-earmark-text me-1"></i>Relatorio
						</a>` : ''}
					</div>
				</div>
			</div>
		`;
	}

	async function openDetail(id) {
		state.modal.show();
		document.getElementById('detail-title').textContent = 'Carregando...';
		document.getElementById('detail-subtitle').textContent = '';
		document.getElementById('detail-badges').innerHTML = '';
		detailItems.innerHTML = '<tr><td colspan="6" class="text-center py-3"><span class="spinner-border spinner-border-sm me-2"></span>Carregando...</td></tr>';
		if (correctionsList) {
			correctionsList.innerHTML = '';
		}
		if (correctionForm) {
			correctionForm.classList.add('d-none');
		}

		const result = await App.api(`/history/${id}`);
		if (!result.ok) {
			App.toast(result.message || 'Falha ao carregar o fechamento.', 'danger');
			state.modal.hide();
			return;
		}

		state.detail = result.data;
		renderDetail();
	}

	function renderDetail() {
		const closing = state.detail;
		document.getElementById('detail-title').textContent =
			`${App.formatShortDate(closing.operational_date)} \u00b7 ${App.cycleTypeLabel(closing.type)} #${closing.id}`;
		document.getElementById('detail-subtitle').textContent =
			`Aberto em ${App.formatDateTime(closing.started_at)} \u00b7 Finalizado em ${App.formatDateTime(closing.finished_at)} \u00b7 ${closing.products_count} produto(s)`;

		document.getElementById('detail-badges').innerHTML = `
			<span class="badge badge-soft-success"><i class="bi bi-lock-fill me-1"></i>Fechado</span>
		`;

		const reportLink = document.getElementById('detail-report-link');
		if (reportLink) {
			reportLink.href = `/relatorios?closing=${closing.id}`;
		}

		detailItems.innerHTML = (closing.items || []).map((item) => itemHtml(item)).join('');
		renderCorrections();
		if (state.canCorrect) {
			fillCorrectionProducts();
		}
	}

	function itemHtml(item) {
		const unit = item.unit;
		const grams = item.grams === null || item.grams === undefined
			? '<span class="text-secondary">\u2014</span>'
			: App.fmtQty(item.grams);
		const lines = [];
		if (item.entries_quantity) {
			lines.push(`<div class="diff-aux text-secondary">Entradas +${App.fmtQty(item.entries_quantity)} ${unit}</div>`);
		}
		const total = item.consolidated === null || item.consolidated === undefined
			? App.fmtQty(item.quantity)
			: App.fmtQty(item.consolidated);

		return `
			<tr>
				<td class="fw-semibold">${App.escapeHtml(item.product_name)}</td>
				<td class="text-center"><span class="badge unit-badge">${unit}</span></td>
				<td class="text-end num text-secondary">${App.fmtQty(item.od_quantity)}</td>
				<td class="text-end num fw-semibold">${App.fmtQty(item.quantity)}</td>
				<td class="text-end num">${grams}</td>
				<td class="text-end consolidated-cell">
					<span class="total">${total} ${unit}</span>
					${lines.join('')}
				</td>
			</tr>
		`;
	}

	function renderCorrections() {
		if (!correctionsList) {
			return;
		}
		const corrections = state.detail.corrections || [];
		if (corrections.length === 0) {
			correctionsList.innerHTML = '<div class="small text-secondary">Nenhuma correcao registrada.</div>';
			return;
		}
		correctionsList.innerHTML = corrections.map((correction) => `
			<div class="correction-item bg-body-tertiary rounded p-2">
				<div class="d-flex justify-content-between flex-wrap gap-1">
					<span class="fw-semibold">${App.escapeHtml(correction.product_name)}</span>
					<span class="small text-secondary">${App.formatDateTime(correction.created_at)}</span>
				</div>
				<div class="small">
					Quantidade corrigida: <span class="fw-semibold">${App.fmtQty(correction.quantity)}</span>
					${correction.reason ? `&middot; <span class="text-secondary">${App.escapeHtml(correction.reason)}</span>` : ''}
				</div>
			</div>
		`).join('');
	}

	function fillCorrectionProducts() {
		if (!correctionProduct || !correctionQuantity || !correctionReason) {
			return;
		}
		correctionProduct.innerHTML = (state.detail.items || []).map((item) => `
			<option value="${item.product_id}">${App.escapeHtml(item.product_name)} (${item.unit})</option>
		`).join('');
		correctionQuantity.value = '';
		correctionReason.value = '';
	}

	async function submitCorrection(event) {
		event.preventDefault();
		if (!state.detail) {
			return;
		}
		const button = correctionForm.querySelector('button[type="submit"]');
		const spinner = button.querySelector('.spinner-border');
		const productId = Number(correctionProduct.value);
		const quantity = Number(correctionQuantity.value);

		if (!Number.isFinite(quantity) || quantity < 0) {
			App.toast('Informe uma quantidade valida para a correcao.', 'warning');
			return;
		}

		button.disabled = true;
		spinner.classList.remove('d-none');

		const result = await App.api(`/history/${state.detail.id}/corrections`, {
			method: 'POST',
			body: {
				product_id: productId,
				quantity,
				reason: correctionReason.value.trim(),
			},
		});

		button.disabled = false;
		spinner.classList.add('d-none');

		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel registrar a correcao.', 'danger');
			return;
		}

		App.toast('Correcao registrada como novo evento.', 'success');
		correctionForm.classList.add('d-none');
		await refreshDetail();
	}

	async function refreshDetail() {
		const result = await App.api(`/history/${state.detail.id}`);
		if (!result.ok) {
			return;
		}
		state.detail = result.data;
		renderDetail();
		loadList();
	}
})();
