(() => {
	'use strict';

	const state = {
		products: [],
		filter: '',
		modal: null,
		importModal: null,
	};

	const tbody = document.getElementById('products-body');
	const filterInput = document.getElementById('product-filter');
	const form = document.getElementById('product-form');
	const modalElement = document.getElementById('productModal');
	const modalTitle = document.getElementById('productModalTitle');
	const idInput = document.getElementById('product-id');
	const nameInput = document.getElementById('product-name');
	const unitInput = document.getElementById('product-unit');
	const repeatInput = document.getElementById('product-repeat');
	const quantityInput = document.getElementById('product-quantity');
	const odInput = document.getElementById('product-od-quantity');
	const categoryInput = document.getElementById('product-category');
	const initialQuantities = document.getElementById('initial-quantities');
	const editNote = document.getElementById('edit-quantity-note');
	const saveButton = document.getElementById('save-product');
	const saveLabel = document.getElementById('save-product-label');
	const importModalElement = document.getElementById('importModal');
	const importForm = document.getElementById('import-form');
	const importFile = document.getElementById('import-file');
	const importErrors = document.getElementById('import-errors');
	const importSubmit = document.getElementById('import-submit');

	document.addEventListener('DOMContentLoaded', () => {
		state.modal = new bootstrap.Modal(modalElement);
		state.importModal = new bootstrap.Modal(importModalElement);

		document.getElementById('new-product').addEventListener('click', openCreate);
		document.getElementById('import-products').addEventListener('click', openImport);
		filterInput.addEventListener('input', () => {
			state.filter = filterInput.value.trim().toLowerCase();
			render();
		});
		form.addEventListener('submit', submit);
		modalElement.addEventListener('hidden.bs.modal', resetForm);
		importForm.addEventListener('submit', submitImport);
		importModalElement.addEventListener('hidden.bs.modal', resetImport);
		load();
	});

	async function load() {
		const result = await App.api('/products');
		if (!result.ok) {
			App.toast(result.message || 'Falha ao carregar os produtos.', 'danger');
			render();
			return;
		}
		state.products = result.data || [];
		render();
	}

	function filtered() {
		if (!state.filter) {
			return state.products;
		}
		return state.products.filter((product) =>
			product.name.toLowerCase().includes(state.filter)
		);
	}

	function render() {
		const list = filtered();
		if (list.length === 0) {
			const message = state.products.length === 0
				? 'Nenhum produto cadastrado. Use <strong>Novo produto</strong> ou <strong>Importar planilha</strong> para comecar.'
				: 'Nenhum produto encontrado para esta busca.';
			tbody.innerHTML = `<tr><td colspan="9"><div class="empty-state"><i class="bi bi-box"></i>${message}</div></td></tr>`;
			return;
		}

		tbody.innerHTML = list.map((product) => `
			<tr>
				<td class="text-end num text-secondary small">#${product.id}</td>
				<td class="fw-semibold">${App.escapeHtml(product.name)}</td>
				<td class="text-center"><span class="badge unit-badge">${product.unit}</span></td>
				<td class="text-center">
					${product.repeat === 'weekly'
						? '<span class="badge text-bg-info">Semanal</span>'
						: '<span class="badge badge-soft-success">Diaria</span>'}
				</td>
				<td class="small">${product.category ? App.escapeHtml(product.category) : '<span class="text-secondary">\u2014</span>'}</td>
				<td class="text-end num text-secondary">${App.fmtQty(product.od_quantity)}</td>
				<td class="text-end">
					<span class="num">${App.fmtQty(product.quantity)}</span>
					${product.grams !== null && product.grams !== undefined
						? `<div class="small text-secondary">GR ${App.fmtQty(product.grams)} g${product.consolidated !== null && product.consolidated !== undefined ? ` \u00b7 total ${App.fmtQty(product.consolidated)}` : ''}</div>`
						: ''}
				</td>
				<td class="text-end small text-secondary">${App.formatDateTime(product.updated_at)}</td>
				<td class="text-end">
					<div class="btn-group btn-group-sm">
						<button class="btn btn-outline-secondary" type="button" data-edit="${product.id}" title="Editar">
							<i class="bi bi-pencil"></i>
						</button>
						<button class="btn btn-outline-danger" type="button" data-delete="${product.id}" title="Remover">
							<i class="bi bi-trash"></i>
						</button>
					</div>
				</td>
			</tr>
		`).join('');

		tbody.querySelectorAll('[data-edit]').forEach((button) => {
			button.addEventListener('click', () => openEdit(Number(button.dataset.edit)));
		});
		tbody.querySelectorAll('[data-delete]').forEach((button) => {
			button.addEventListener('click', () => removeProduct(Number(button.dataset.delete)));
		});
	}

	function resetForm() {
		form.reset();
		idInput.value = '';
		form.classList.remove('was-validated');
		[nameInput, quantityInput, odInput, categoryInput].forEach((input) => input.classList.remove('is-invalid'));
		quantityInput.value = '';
		odInput.value = '';
		categoryInput.value = '';
		modalTitle.textContent = 'Novo produto';
		saveLabel.textContent = 'Salvar';
		initialQuantities.classList.remove('d-none');
		editNote.classList.add('d-none');
	}

	function openCreate() {
		resetForm();
		state.modal.show();
		setTimeout(() => nameInput.focus(), 200);
	}

	function openEdit(id) {
		const product = state.products.find((item) => item.id === id);
		if (!product) {
			return;
		}
		resetForm();
		idInput.value = String(product.id);
		nameInput.value = product.name;
		unitInput.value = product.unit;
		repeatInput.value = product.repeat;
		quantityInput.value = '';
		odInput.value = '';
		categoryInput.value = product.category || '';
		initialQuantities.classList.add('d-none');
		editNote.classList.remove('d-none');
		modalTitle.textContent = 'Editar produto';
		saveLabel.textContent = 'Salvar alteracoes';
		state.modal.show();
	}

	async function submit(event) {
		event.preventDefault();
		if (!nameInput.value.trim()) {
			nameInput.classList.add('is-invalid');
			return;
		}
		nameInput.classList.remove('is-invalid');

		const editing = Boolean(idInput.value);
		const body = {
			name: nameInput.value.trim(),
			unit: unitInput.value,
			repeat: repeatInput.value,
			category: categoryInput.value.trim(),
		};

		if (!editing) {
			if (quantityInput.value !== '') {
				body.quantity = Number(quantityInput.value);
			}
			if (odInput.value !== '') {
				body.od_quantity = Number(odInput.value);
			}
		}

		saveButton.disabled = true;
		saveButton.querySelector('.spinner-border').classList.remove('d-none');

		const result = editing
			? await App.api(`/products?id=${idInput.value}`, { method: 'PATCH', body })
			: await App.api('/products', { method: 'POST', body });

		saveButton.disabled = false;
		saveButton.querySelector('.spinner-border').classList.add('d-none');

		if (!result.ok) {
			if (result.status === 409) {
				nameInput.classList.add('is-invalid');
			}
			App.toast(result.message || 'Nao foi possivel salvar o produto.', 'danger');
			return;
		}

		App.toast(editing ? 'Produto atualizado.' : 'Produto criado.', 'success');
		state.modal.hide();
		await load();
	}

	async function removeProduct(id) {
		const product = state.products.find((item) => item.id === id);
		if (!product) {
			return;
		}
		if (!window.confirm(`Remover o produto "${product.name}"?`)) {
			return;
		}
		const result = await App.api(`/products?id=${id}`, { method: 'DELETE' });
		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel remover o produto.', 'danger');
			return;
		}
		App.toast('Produto removido.', 'success');
		await load();
	}

	function openImport() {
		resetImport();
		state.importModal.show();
	}

	function resetImport() {
		importForm.reset();
		importErrors.classList.add('d-none');
		importErrors.innerHTML = '';
		importFile.classList.remove('is-invalid');
	}

	function showImportErrors(message, errors) {
		const list = Array.isArray(errors) && errors.length > 0 ? errors : [message];
		importErrors.innerHTML =
			`<div class="fw-semibold mb-1">${App.escapeHtml(message || 'Nao foi possivel importar a planilha.')}</div>` +
			(list.length > 1
				? `<ul class="mb-0 ps-3">${list.slice(0, 20).map((item) => `<li>${App.escapeHtml(item)}</li>`).join('')}</ul>`
				: '');
		importErrors.classList.remove('d-none');
	}

	async function submitImport(event) {
		event.preventDefault();
		const file = importFile.files && importFile.files[0];
		if (!file) {
			importFile.classList.add('is-invalid');
			showImportErrors('Selecione uma planilha CSV ou XLSX.', []);
			return;
		}
		importFile.classList.remove('is-invalid');
		importErrors.classList.add('d-none');

		const formData = new FormData();
		formData.append('file', file);

		importSubmit.disabled = true;
		importSubmit.querySelector('.spinner-border').classList.remove('d-none');
		const result = await App.api('/products/import', { method: 'POST', body: formData });
		importSubmit.disabled = false;
		importSubmit.querySelector('.spinner-border').classList.add('d-none');

		if (!result.ok) {
			const data = result.data || {};
			showImportErrors(result.message || data.msg || 'Nao foi possivel importar a planilha.', data.errors);
			App.toast(result.message || 'Nao foi possivel importar a planilha.', 'danger');
			return;
		}

		const count = result.data.created_count || 0;
		App.toast(`${count} produto(s) importado(s) com sucesso.`, 'success');
		state.importModal.hide();
		await load();
	}
})();
