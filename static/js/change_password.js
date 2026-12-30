document.getElementById('change-password-form').addEventListener('submit', (event) => {
	const form = event.currentTarget;
	if (!form.checkValidity()) {
		return;
	}
	const button = form.querySelector('button[type="submit"]');
	button.disabled = true;
	document.getElementById('change-spinner').classList.remove('d-none');
});
