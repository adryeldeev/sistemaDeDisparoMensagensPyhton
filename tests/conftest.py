import sys
from pathlib import Path

# permite "import contatos", "import mensagens" etc. nos testes
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
