/* Gestao de usuarios na tela de Configuracoes (somente administradores). */
(() => {
	'use strict';

	const state = { users: [], roles: [], editing: null };
	const body = document.getElementById('users-body');
	if (!body) {
		return;
	}
	const auditBody = document.getElementById('audit-body');
	const userModalEl = document.getElementById('userModal');
	const resetModalEl = document.getElementById('resetModal');
	const userModal = userModalEl ? new bootstrap.Modal(userModalEl) : null;
	const resetModal = resetModalEl ? new bootstrap.Modal(resetModalEl) : null;
	const userForm = document.getElementById('user-form');
	const resetForm = document.getElementById('reset-form');

	document.addEventListener('DOMContentLoaded', () => {
		document.getElementById('new-user-button').addEventListener('click', openCreate);
		userForm.addEventListener('submit', submitUser);
		resetForm.addEventListener('submit', submitReset);
		userModalEl.addEventListener('hidden.bs.modal', () => {
			userForm.reset();
			document.getElementById('user-id').value = '';
			document.getElementById('user-form-error').classList.add('d-none');
		});
		loadUsers();
		loadAudit();
		App.live.onScopes(['settings'], () => loadUsers());
	});

	async function loadUsers() {
		body.innerHTML = '<tr><td colspan="6" class="text-center py-3"><span class="spinner-border spinner-border-sm me-2"></span>Carregando usuários...</td></tr>';
		const result = await App.api('/users');
		if (!result.ok) {
			body.innerHTML = `<tr><td colspan="6"><div class="alert alert-danger mb-0">${App.escapeHtml(result.message)}</div></td></tr>`;
			return;
		}
		state.users = result.data.users || [];
		state.roles = result.data.roles || [];
		renderUsers();
	}

	function renderUsers() {
		if (!state.users.length) {
			body.innerHTML = '<tr><td colspan="6" class="text-center text-secondary py-3">Nenhum usuário cadastrado.</td></tr>';
			return;
		}
		body.innerHTML = state.users.map((user) => `
			<tr>
				<td data-label="Usuário">
					<div class="settings-table__value">
						<div class="fw-semibold">${App.escapeHtml(user.display_name || user.username)}</div>
						<div class="small text-secondary">@${App.escapeHtml(user.username)}</div>
						${user.must_change_password ? '<span class="badge badge-soft-warning mt-1">Troca de senha pendente</span>' : ''}
					</div>
				</td>
				<td data-label="Perfil">
					<div class="settings-table__value"><span class="badge ${user.role === 'admin' ? 'badge-soft-primary' : 'badge-soft-secondary'}">${App.escapeHtml(user.role_label)}</span></div>
				</td>
				<td data-label="Status">
					<div class="settings-table__value">
						<span class="badge ${user.active ? 'badge-soft-success' : 'badge-soft-danger'}">
							<i class="bi ${user.active ? 'bi-check-circle-fill' : 'bi-x-circle-fill'} me-1"></i>${user.active ? 'Ativo' : 'Inativo'}
						</span>
					</div>
				</td>
				<td data-label="Criado em"><div class="settings-table__value small text-secondary">${App.formatDateTime(user.created_at)}</div></td>
				<td data-label="Último acesso"><div class="settings-table__value small text-secondary">${user.last_login_at ? App.formatDateTime(user.last_login_at) : 'Nunca acessou'}</div></td>
				<td data-label="Ações" class="text-end">
					<div class="settings-table__value d-inline-flex flex-wrap gap-1 justify-content-end">
						<button class="btn btn-sm btn-outline-primary" type="button" data-edit="${user.id}" title="Editar usuario">
							<i class="bi bi-pencil"></i><span class="visually-hidden">Editar</span>
						</button>
						<button class="btn btn-sm btn-outline-warning" type="button" data-reset="${user.id}" title="Redefinir senha">
							<i class="bi bi-key"></i><span class="visually-hidden">Redefinir senha</span>
						</button>
						<button class="btn btn-sm btn-outline-secondary" type="button" data-revoke="${user.id}" title="Encerrar sessoes" ${user.username === (document.body.dataset.username || '') ? 'disabled' : ''}>
							<i class="bi bi-box-arrow-right"></i><span class="visually-hidden">Encerrar sessoes</span>
						</button>
					</div>
				</td>
			</tr>
		`).join('');
		body.querySelectorAll('[data-edit]').forEach((button) => {
			button.addEventListener('click', () => openEdit(Number(button.dataset.edit)));
		});
		body.querySelectorAll('[data-reset]').forEach((button) => {
			button.addEventListener('click', () => openReset(Number(button.dataset.reset)));
		});
		body.querySelectorAll('[data-revoke]').forEach((button) => {
			button.addEventListener('click', () => revokeSessions(Number(button.dataset.revoke)));
		});
	}

	function openCreate() {
		state.editing = null;
		document.getElementById('user-modal-title').textContent = 'Novo usuário';
		document.getElementById('user-id').value = '';
		document.getElementById('user-username').value = '';
		document.getElementById('user-display-name').value = '';
		document.getElementById('user-role').value = 'operator';
		document.getElementById('user-password').value = '';
		document.getElementById('user-password').required = true;
		document.getElementById('user-password-group').classList.remove('d-none');
		document.getElementById('user-active-group').classList.add('d-none');
		document.getElementById('user-form-error').classList.add('d-none');
		userModal.show();
	}

	function openEdit(id) {
		const user = state.users.find((item) => item.id === id);
		if (!user) {
			return;
		}
		state.editing = user;
		document.getElementById('user-modal-title').textContent = 'Editar usuário';
		document.getElementById('user-id').value = String(user.id);
		document.getElementById('user-username').value = user.username;
		document.getElementById('user-display-name').value = user.display_name || '';
		document.getElementById('user-role').value = user.role;
		document.getElementById('user-password').value = '';
		document.getElementById('user-password').required = false;
		document.getElementById('user-password-group').classList.add('d-none');
		document.getElementById('user-active-group').classList.remove('d-none');
		document.getElementById('user-active').checked = Boolean(user.active);
		document.getElementById('user-form-error').classList.add('d-none');
		userModal.show();
	}

	async function submitUser(event) {
		event.preventDefault();
		const errorBox = document.getElementById('user-form-error');
		errorBox.classList.add('d-none');
		const id = document.getElementById('user-id').value;
		const editing = Boolean(id);
		const body = {
			username: document.getElementById('user-username').value.trim(),
			display_name: document.getElementById('user-display-name').value.trim(),
			role: document.getElementById('user-role').value,
		};
		if (editing) {
			body.active = document.getElementById('user-active').checked;
		} else {
			body.password = document.getElementById('user-password').value;
		}
		const button = document.getElementById('user-save-button');
		button.disabled = true;
		button.querySelector('.spinner-border').classList.remove('d-none');
		const result = await App.api(editing ? `/users/${id}` : '/users', {
			method: editing ? 'PATCH' : 'POST',
			body,
		});
		button.disabled = false;
		button.querySelector('.spinner-border').classList.add('d-none');
		if (!result.ok) {
			errorBox.textContent = result.message || 'Nao foi possivel salvar o usuario.';
			errorBox.classList.remove('d-none');
			return;
		}
		userModal.hide();
		App.toast(result.message || 'Usuário salvo.', 'success');
		await loadUsers();
		await loadAudit();
	}

	function openReset(id) {
		const user = state.users.find((item) => item.id === id);
		if (!user) {
			return;
		}
		document.getElementById('reset-user-id').value = String(id);
		document.getElementById('reset-user-label').textContent = `Definir nova senha temporaria para @${user.username}.`;
		document.getElementById('reset-password').value = '';
		document.getElementById('reset-form-error').classList.add('d-none');
		resetModal.show();
	}

	async function submitReset(event) {
		event.preventDefault();
		const errorBox = document.getElementById('reset-form-error');
		errorBox.classList.add('d-none');
		const id = document.getElementById('reset-user-id').value;
		const password = document.getElementById('reset-password').value;
		const result = await App.api(`/users/${id}/reset-password`, {
			method: 'POST',
			body: { password },
		});
		if (!result.ok) {
			errorBox.textContent = result.message || 'Nao foi possivel redefinir a senha.';
			errorBox.classList.remove('d-none');
			return;
		}
		resetModal.hide();
		App.toast(result.message || 'Senha redefinida.', 'success');
		await loadUsers();
		await loadAudit();
	}

	async function revokeSessions(id) {
		const result = await App.api(`/users/${id}/revoke-sessions`, {
			method: 'POST',
			body: {},
		});
		if (!result.ok) {
			App.toast(result.message || 'Nao foi possivel encerrar as sessoes.', 'danger');
			return;
		}
		App.toast(result.message || 'Sessões encerradas.', 'success');
		await loadAudit();
	}

	async function loadAudit() {
		if (!auditBody) {
			return;
		}
		const result = await App.api('/settings/audit');
		if (!result.ok) {
			auditBody.innerHTML = `<tr><td colspan="5"><div class="alert alert-danger mb-0">${App.escapeHtml(result.message)}</div></td></tr>`;
			return;
		}
		const rows = (result.data || []).slice(0, 40);
		if (!rows.length) {
			auditBody.innerHTML = '<tr><td colspan="5" class="text-center text-secondary py-3">Nenhum evento registrado.</td></tr>';
			return;
		}
		auditBody.innerHTML = rows.map((entry) => {
			const resultBadge = entry.result === 'success'
				? 'badge-soft-success'
				: entry.result === 'denied'
					? 'badge-soft-warning'
					: 'badge-soft-danger';
			const details = entry.details
				? App.escapeHtml(JSON.stringify(entry.details))
				: '';
			return `
				<tr>
					<td data-label="Data/hora"><div class="settings-table__value small text-secondary text-nowrap">${App.formatDateTime(entry.created_at)}</div></td>
					<td data-label="Ator"><div class="settings-table__value small">${App.escapeHtml(entry.actor_username || 'sistema')}</div></td>
					<td data-label="Ação"><div class="settings-table__value"><code class="small">${App.escapeHtml(entry.action)}</code></div></td>
					<td data-label="Resultado"><div class="settings-table__value"><span class="badge ${resultBadge}">${App.escapeHtml(entry.result)}</span></div></td>
					<td data-label="Detalhes"><div class="settings-table__value small text-secondary text-break">${details || '\u2014'}</div></td>
				</tr>
			`;
		}).join('');
	}
})();
