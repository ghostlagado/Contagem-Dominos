from utils.db import db


class Setting(db.Model):
    """Configuracao chave/valor persistida em SQLite."""

    key = db.Column(db.String(80), primary_key=True, nullable=False)
    value = db.Column(db.String(120), nullable=False)
