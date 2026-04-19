import sys

from PyQt5.QtWidgets import QApplication, QDialog

from reels_manager.db.database import DatabaseManager
from reels_manager.ui.dialogs import LoginDialog
from reels_manager.ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    db_manager = DatabaseManager()

    login_dialog = LoginDialog(db_manager)
    if login_dialog.exec_() == QDialog.Accepted and login_dialog.user:
        window = MainWindow(db_manager, login_dialog.user)
        window.show()
        sys.exit(app.exec_())
    else:
        db_manager.conn.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
