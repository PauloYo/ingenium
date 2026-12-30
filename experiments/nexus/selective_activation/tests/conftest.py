import sys
from pathlib import Path

# Raiz do repositório no sys.path: o pacote é importado como experiments.nexus.graph_management
# (mesma forma de `python -m`). Nada de src/ é importado.
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
