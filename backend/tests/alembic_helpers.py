from pathlib import Path

from alembic.config import Config

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def alembic_config(url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    # ConfigParser treats "%" specially; URLs may contain percent-encoded characters.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config
