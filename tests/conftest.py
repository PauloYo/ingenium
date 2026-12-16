import sys
from pathlib import Path

# Os testes do S1 importam os módulos de produção de src/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_ask_session():
    """Cada teste começa uma sessão nova do comando `ask` (o contexto vive em um módulo)."""
    import skills.ask as ask_skill

    ask_skill._session = None
    yield
    ask_skill._session = None
