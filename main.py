"""
MorphStudio - Professzionális képmorfáló alkalmazás
Indítás: python main.py
"""

import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QFont
from gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Alap betűtípus
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    # Főablak
    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
