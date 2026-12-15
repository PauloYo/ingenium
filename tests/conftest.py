import sys
from pathlib import Path

# Os testes do S1 importam os módulos de produção de src/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
