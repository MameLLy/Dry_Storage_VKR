"""
Точка входа (совместимость со старым именем файла).

Запуск: из папки проекта выполните
    python Dry_Storage_Manager.py
или
    python -m reels_manager.main
"""

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from reels_manager.main import main

if __name__ == "__main__":
    main()
