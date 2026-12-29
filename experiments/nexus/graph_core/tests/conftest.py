import sys
from pathlib import Path

# O pacote graph_core mora em experiments/nexus/; nada de src/ é importado aqui.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
