window.App = (() => {
	'use strict';

	const STATUS = {
		waste: {
			label: 'Desperdicio',
			icon: 'bi-exclamation-octagon-fill',
			badge: 'badge-soft-danger',
			row: 'row-waste',
		},
		surplus: {
			label: 'Sobra',
			icon: 'bi-arrow-up-circle-fill',
			badge: 'badge-soft-warning',
			row: 'row-surplus',
		},
		normal: {
			label: 'Normal',
			icon: 'bi-check-circle-fill',
			badge: 'badge-soft-success',
			row: '',
		},
		first: {
			label: '1a contagem',
			icon: 'bi-flag',
			badge: 'badge-soft-secondary',
			row: '',
		},
		pending: {
			label: 'Pendente',
			icon: 'bi-hourglass-split',
			badge: 'badge-soft-secondary',
			row: '',
		},
	};

	function escapeHtml(value) {
		return String(value ?? '')
			.replaceAll('&', '&amp;')
			.replaceAll('<', '&lt;')
			.replaceAll('>', '&gt;')
			.replaceAll('"', '&quot;')
			.replaceAll("'", '&#039;');
	}

	function toast(message, variant = 'primary', delay = 4000) {
		const container = document.getElementById('toast-container');
		if (!container) {
			return;
		}
		const element = document.createElement('div');
		element.className = `toast align-items-center text-bg-${variant} border-0`;
		element.setAttribute('role', 'status');
		element.setAttribute('aria-live', 'polite');
		element.innerHTML = `
			<div class="d-flex">
				<div class="toast-body">${escapeHtml(message)}</div>
				<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Fechar"></button>
			</div>
		`;
		container.appendChild(element);
		const instance = new bootstrap.Toast(element, { delay });
		element.addEventListener('hidden.bs.toast', () => element.remove());
		instance.show();
	}

	async function api(url, { method = 'GET', body = null } = {}) {
		const options = { method, headers: {} };
		if (body !== null) {
			options.headers['Content-Type'] = 'application/json';
			options.body = JSON.stringify(body);
		}
		try {
			const response = await fetch(url, options);
			let data = null;
			try {
				data = await response.json();
			} catch (error) {
				data = null;
			}
			const ok = response.ok && (data === null || data.ok !== false);
			return {
				ok,
				status: response.status,
				data,
				message: (data && data.msg) || (ok ? 'Sucesso' : 'Falha na operacao'),
			};
		} catch (error) {
			return {
				ok: false,
				status: 0,
				data: null,
				message: 'Falha de conexao com o servidor.',
			};
		}
	}

	function debounce(fn, delay = 500) {
		let timer = null;
		return (...args) => {
			clearTimeout(timer);
			timer = setTimeout(() => fn(...args), delay);
		};
	}

	function fmtQty(value) {
		if (value === null || value === undefined || value === '') {
			return '\u2014';
		}
		const number = Number(value);
		if (!Number.isFinite(number)) {
			return '\u2014';
		}
		return number.toLocaleString('pt-BR', { maximumFractionDigits: 3 });
	}

	function fmtPct(value) {
		if (value === null || value === undefined) {
			return '';
		}
		const number = Number(value);
		if (!Number.isFinite(number)) {
			return '';
		}
		return `${number.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`;
	}

	function dateParts(dateStr) {
		const [year, month, day] = String(dateStr).split('-').map(Number);
		return new Date(year, (month || 1) - 1, day || 1, 12, 0, 0);
	}

	function formatLongDate(dateStr) {
		if (!dateStr) {
			return '\u2014';
		}
		return dateParts(dateStr).toLocaleDateString('pt-BR', {
			weekday: 'long',
			day: '2-digit',
			month: 'long',
			year: 'numeric',
		});
	}

	function formatShortDate(dateStr) {
		if (!dateStr) {
			return '\u2014';
		}
		return dateParts(dateStr).toLocaleDateString('pt-BR');
	}

	function formatDateTime(iso) {
		if (!iso) {
			return '\u2014';
		}
		const date = new Date(iso);
		if (Number.isNaN(date.getTime())) {
			return '\u2014';
		}
		return date.toLocaleString('pt-BR', {
			day: '2-digit',
			month: '2-digit',
			year: 'numeric',
			hour: '2-digit',
			minute: '2-digit',
		});
	}

	function variationBadge(variation) {
		const status = (variation && variation.status) || 'pending';
		const meta = STATUS[status] || STATUS.pending;
		const pct = status === 'waste' || status === 'surplus'
			? fmtPct(variation.pct)
			: '';
		const suffix = pct ? ` ${pct}` : '';
		return `<span class="badge ${meta.badge}"><i class="bi ${meta.icon} me-1"></i>${meta.label}${suffix}</span>`;
	}

	function statusMeta(status) {
		return STATUS[status] || STATUS.pending;
	}

	function rowClass(status) {
		return statusMeta(status).row;
	}

	function stepFor(unit) {
		return unit === 'KG' ? '0.001' : '1';
	}

	function inputValue(value) {
		if (value === null || value === undefined) {
			return '';
		}
		return String(value);
	}

	function capitalize(text) {
		return text ? text.charAt(0).toUpperCase() + text.slice(1) : '';
	}

	return {
		STATUS,
		api,
		capitalize,
		debounce,
		escapeHtml,
		fmtPct,
		fmtQty,
		formatDateTime,
		formatLongDate,
		formatShortDate,
		inputValue,
		rowClass,
		statusMeta,
		stepFor,
		toast,
		variationBadge,
	};
})();
