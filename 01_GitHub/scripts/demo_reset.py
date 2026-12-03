"""Дерекқорды тазалау: python scripts/demo_reset.py — келесі іске қосуда демо-деректер қайта жүктеледі."""
import os
import shutil

shutil.rmtree(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "instance"), ignore_errors=True)
print("Тазаланды. run.py файлын қайта іске қосыңыз.")
