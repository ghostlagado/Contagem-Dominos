from datetime import datetime, timezone

from utils.socket import socket


def emit_state(scopes, reason=None, **extra):
    """Notifica clientes conectados apos uma alteracao confirmada no banco."""
    payload = {
        "scopes": list(scopes),
        "reason": reason,
        "at": datetime.now(timezone.utc).isoformat(),
    }
    payload.update(extra)
    socket.emit("state:changed", payload)