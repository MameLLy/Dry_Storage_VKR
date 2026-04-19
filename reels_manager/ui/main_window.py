import os
from datetime import datetime
from typing import Optional

from PyQt5 import QtWidgets
from PyQt5.QtCore import QDate, Qt, QTimer
from PyQt5.QtGui import QBrush, QColor, QKeySequence
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QActionGroup,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from reels_manager.db.database import DatabaseManager
from reels_manager.ui.dialogs import (
    NomenclatureDialog,
    ScanDialog,
    UsersDialog,
    resolve_after_failed_can_withdraw,
)


class MainWindow(QMainWindow):
    def __init__(self, db_manager: DatabaseManager, current_user: dict):
        super().__init__()
        self.db_manager = db_manager
        self.current_user = current_user
        self.current_operation: Optional[str] = "storage"
        self._reels_table_programmatic_update = False
        self.init_ui()
        QTimer.singleShot(400, self._show_drying_reminders_if_needed)

    def init_ui(self):
        self.setWindowTitle("Система учета катушек v3.1")
        self.setGeometry(100, 100, 960, 540)

        self.setStyleSheet(
            """
            QMainWindow {
                background-color: #ffffff;
            }
            QMenuBar {
                background-color: #ffffff;
                color: #575756;
            }
            QToolBar {
                background-color: #f0f0f0;
                border: none;
                spacing: 5px;
            }
            QToolButton {
                background-color: transparent;
                color: #575756;
                padding: 5px;
                border-radius: 3px;
            }
            QToolButton:hover {
                background-color: #e0e0e0;
            }
            QPushButton {
                background-color: #009bdf;
                color: white;
                border: none;
                padding: 8px 15px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #007bbf;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
            QTreeWidget {
                border: 1px solid #cccccc;
                border-radius: 4px;
            }
            QTableWidget {
                border: 1px solid #cccccc;
                border-radius: 4px;
                gridline-color: #e0e0e0;
            }
            QHeaderView::section {
                background-color: #f5f5f5;
                color: #575756;
                padding: 5px;
                border: none;
            }
            QLineEdit, QDateEdit {
                border: 1px solid #cccccc;
                border-radius: 4px;
                padding: 5px;
            }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #cccccc;
                border-radius: 4px;
                margin-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
            QStatusBar::item {
                border: none;
            }
            QRadioButton {
                padding: 5px;
            }
            QRadioButton::indicator {
                width: 13px;
                height: 13px;
            }
        """
        )

        self.setup_menus()
        self.setup_toolbar()
        self.setup_central_widget()
        self.setup_statusbar()
        self._setup_cancel_operation_shortcut()
        self._setup_search_shortcut()
        self.set_operation("storage")

    def setup_menus(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu("Файл")
        file_menu.addAction("Импорт базы reels_database.xlsx", self.import_reels_database)
        file_menu.addAction("Экспорт в Excel", self.export_to_excel)
        file_menu.addSeparator()
        file_menu.addAction("Выход", self.close, "Ctrl+Q")

        operations_menu = menubar.addMenu("Операции")
        operations_menu.addAction("Поместить в шкаф", lambda: self.start_operation("storage"))
        operations_menu.addAction("Изъять из шкафа", lambda: self.start_operation("withdrawal"))

        data_menu = menubar.addMenu("Данные")
        data_menu.addAction("Управление номенклатурой", self.open_nomenclature_dialog)
        data_menu.addAction("Все катушки", self.show_all_reels)

        help_menu = menubar.addMenu("Справка")
        help_menu.addAction("О программе", self.show_about)

        if self.current_user.get("is_admin"):
            admin_menu = menubar.addMenu("Администрирование")
            admin_menu.addAction("Пользователи", self.open_users_dialog)
        
        help_menu = menubar.addMenu(self.current_user.get("username"))

    def setup_toolbar(self):
        toolbar = self.addToolBar("Панель операций")
        toolbar.setMovable(False)

        self.operation_group = QActionGroup(self)
        self.operation_group.setExclusive(False)

        self.storage_action = QtWidgets.QAction("📥 Поместить", self)
        self.storage_action.setCheckable(True)
        self.storage_action.setChecked(True)
        self.storage_action.toggled.connect(self._on_storage_action_toggled)
        self.operation_group.addAction(self.storage_action)
        toolbar.addAction(self.storage_action)

        self.withdrawal_action = QtWidgets.QAction("📤 Изъять", self)
        self.withdrawal_action.setCheckable(True)
        self.withdrawal_action.toggled.connect(self._on_withdrawal_action_toggled)
        self.operation_group.addAction(self.withdrawal_action)
        toolbar.addAction(self.withdrawal_action)

        toolbar.addSeparator()

        self.scan_action = QtWidgets.QAction("🔍 Сканировать", self)
        self.scan_action.triggered.connect(self.start_scan)
        toolbar.addAction(self.scan_action)

        toolbar.addSeparator()

        import_action = QtWidgets.QAction("📁 Импорт", self)
        import_action.triggered.connect(self.import_reels_database)
        toolbar.addAction(import_action)

        export_action = QtWidgets.QAction("💾 Экспорт", self)
        export_action.triggered.connect(self.export_to_excel)
        toolbar.addAction(export_action)

        toolbar.addSeparator()

        refresh_action = QtWidgets.QAction("🔄 Обновить", self)
        refresh_action.triggered.connect(self.refresh_data_and_drying_reminders)
        toolbar.addAction(refresh_action)

    def setup_central_widget(self):
        central_widget = QWidget()
        main_layout = QHBoxLayout(central_widget)

        left_panel = QWidget()
        left_panel.setMaximumWidth(300)
        left_layout = QVBoxLayout(left_panel)

        tree_group = QGroupBox("Номенклатура")
        tree_layout = QVBoxLayout()

        self.nomenclature_tree = QTreeWidget()
        self.nomenclature_tree.setHeaderLabels(["Номенклатура", "Код УПП"])
        self.nomenclature_tree.setColumnWidth(0, 150)
        self.nomenclature_tree.itemClicked.connect(self.on_nomenclature_selected)
        tree_layout.addWidget(self.nomenclature_tree)

        tree_group.setLayout(tree_layout)
        left_layout.addWidget(tree_group)

        stats_group = QGroupBox("Статистика")
        stats_layout = QVBoxLayout()

        self.stats_label = QLabel("Всего катушек: 0")
        self.stats_storage_label = QLabel("На хранении: 0")
        self.stats_withdrawn_label = QLabel("Изъято: 0")
        self.stats_expired_label = QLabel("Просрочено: 0")

        stats_layout.addWidget(self.stats_label)
        stats_layout.addWidget(self.stats_storage_label)
        stats_layout.addWidget(self.stats_withdrawn_label)
        stats_layout.addWidget(self.stats_expired_label)

        stats_group.setLayout(stats_layout)
        left_layout.addWidget(stats_group)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)

        table_group = QGroupBox("Катушки")
        table_layout = QVBoxLayout()

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Серия:"))
        self.search_series_input = QLineEdit()
        self.search_series_input.setPlaceholderText("Часть серии")
        self.search_series_input.returnPressed.connect(self.run_reels_search)
        search_row.addWidget(self.search_series_input, 1)
        search_row.addWidget(QLabel("Номенклатура:"))
        self.search_part_input = QLineEdit()
        self.search_part_input.setPlaceholderText("Часть номера")
        self.search_part_input.returnPressed.connect(self.run_reels_search)
        search_row.addWidget(self.search_part_input, 1)
        self.search_btn = QPushButton("Найти")
        self.search_btn.clicked.connect(self.run_reels_search)
        search_row.addWidget(self.search_btn)
        self.search_clear_btn = QPushButton("Сбросить")
        self.search_clear_btn.clicked.connect(self.clear_reels_search)
        search_row.addWidget(self.search_clear_btn)
        table_layout.addLayout(search_row)

        self.reels_table = QTableWidget()
        self.reels_table.setColumnCount(10)
        self.reels_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Серия",
                "Код УПП",
                "Номенклатура",
                "Дата годности",
                "Дата помещения",
                "Дата изъятия",
                "Статус",
                "Описание",
                "Индикация",
            ]
        )
        self.reels_table.setColumnWidth(0, 50)
        self.reels_table.setColumnWidth(1, 100)
        self.reels_table.setColumnWidth(2, 100)
        self.reels_table.setColumnWidth(3, 120)
        self.reels_table.setColumnWidth(4, 100)
        self.reels_table.setColumnWidth(5, 100)
        self.reels_table.setColumnWidth(6, 100)
        self.reels_table.setColumnWidth(7, 100)
        self.reels_table.setColumnWidth(9, 100)
        self.reels_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.reels_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.reels_table.itemDoubleClicked.connect(self.on_coil_double_click)
        self.reels_table.cellClicked.connect(self._on_reel_cell_clicked_for_operation)
        table_layout.addWidget(self.reels_table)

        table_group.setLayout(table_layout)
        right_layout.addWidget(table_group)
        self.show_all_reels()

        btn_layout = QHBoxLayout()
        self.withdraw_btn = QPushButton("Отметить изъятие")
        self.withdraw_btn.clicked.connect(lambda: self.start_operation("withdrawal"))
        btn_layout.addWidget(self.withdraw_btn)

        self.edit_btn = QPushButton("Редактировать")
        self.edit_btn.clicked.connect(self.edit_coil)
        btn_layout.addWidget(self.edit_btn)

        self.delete_btn = QPushButton("Удалить")
        self.delete_btn.clicked.connect(self.delete_coil)
        btn_layout.addWidget(self.delete_btn)

        right_layout.addLayout(btn_layout)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([250, 700])

        main_layout.addWidget(splitter)
        self.setCentralWidget(central_widget)

        self.apply_permissions_to_ui()
        self.load_nomenclature_tree()

    def apply_permissions_to_ui(self):
        can_edit = self.current_user.get("can_edit") or self.current_user.get("is_admin")
        can_delete = self.current_user.get("can_delete") or self.current_user.get("is_admin")

        self.edit_btn.setEnabled(bool(can_edit))
        self.delete_btn.setEnabled(bool(can_delete))

    def setup_statusbar(self):
        self.statusbar = self.statusBar()
        self.statusbar.showMessage("Готово к работе")

    def _setup_cancel_operation_shortcut(self):
        """Esc: снять режимы «Поместить» и «Изъять» — без активной операции."""
        esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        esc.setContext(Qt.WindowShortcut)
        esc.activated.connect(self.cancel_active_operation_mode)

    def _make_reel_indicator_item(self, state: str) -> QTableWidgetItem:
        #labels = {"green": "Зелёный", "red": "Красный", "yellow": "Жёлтый"}
        fg_bg = {
            "green": ("#1b5e20", "#c8e6c9"),
            "red": ("#b71c1c", "#ffcdd2"),
            "yellow": ("#f57f17", "#fff9c4"),
        }
        #label = labels.get(state, labels["green"])
        fg, bg = fg_bg.get(state, fg_bg["green"])
        item = QTableWidgetItem()
        item.setTextAlignment(Qt.AlignCenter)
        item.setForeground(QBrush(QColor(fg)))
        item.setBackground(QBrush(QColor(bg)))
        item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        return item

    def _setup_search_shortcut(self):
        find_sc = QShortcut(QKeySequence.Find, self)
        find_sc.setContext(Qt.WindowShortcut)
        find_sc.activated.connect(self._focus_reels_search)

    def _set_operation_toolbar_checked(self, storage: bool, withdrawal: bool) -> None:
        self.storage_action.blockSignals(True)
        self.withdrawal_action.blockSignals(True)
        self.storage_action.setChecked(storage)
        self.withdrawal_action.setChecked(withdrawal)
        self.storage_action.blockSignals(False)
        self.withdrawal_action.blockSignals(False)

    def _on_storage_action_toggled(self, checked: bool) -> None:
        if checked:
            self.withdrawal_action.blockSignals(True)
            self.withdrawal_action.setChecked(False)
            self.withdrawal_action.blockSignals(False)
            self.set_operation("storage")
        elif not self.withdrawal_action.isChecked():
            self.set_operation(None)

    def _on_withdrawal_action_toggled(self, checked: bool) -> None:
        if checked:
            self.storage_action.blockSignals(True)
            self.storage_action.setChecked(False)
            self.storage_action.blockSignals(False)
            self.set_operation("withdrawal")
        elif not self.storage_action.isChecked():
            self.set_operation(None)

    def cancel_active_operation_mode(self):
        """Esc: отключить «Изъять» и «Поместить», режим операции не выбран."""
        if self.current_operation is None:
            self.reels_table.clearSelection()
            self.statusbar.showMessage("Нет активной операции.", 2500)
            return
        self._set_operation_toolbar_checked(False, False)
        self.current_operation = None
        self.reels_table.clearSelection()
        self.statusbar.showMessage("Операция отменена. Выберите режим или откройте меню «Операции».", 5000)

    def populate_reels_table(self, reels):
        self._reels_table_programmatic_update = True
        try:
            self.reels_table.setRowCount(len(reels))
            for row, coil in enumerate(reels):
                self.reels_table.setItem(row, 0, QTableWidgetItem(str(coil[0])))
                self.reels_table.setItem(row, 1, QTableWidgetItem(coil[1]))
                self.reels_table.setItem(row, 2, QTableWidgetItem(coil[2] or ""))
                self.reels_table.setItem(row, 3, QTableWidgetItem(coil[3] or ""))
                self.reels_table.setItem(row, 4, QTableWidgetItem(str(coil[5] or "")))
                self.reels_table.setItem(row, 5, QTableWidgetItem(str(coil[6] or "")))
                self.reels_table.setItem(row, 6, QTableWidgetItem(str(coil[7] or "")))
                self.reels_table.setItem(row, 7, QTableWidgetItem(coil[8]))
                self.reels_table.setItem(row, 8, QTableWidgetItem(coil[4] or ""))
                ind = self.db_manager.reel_indicator_state(coil)
                self.reels_table.setItem(row, 9, self._make_reel_indicator_item(ind))
        finally:
            self._reels_table_programmatic_update = False

    def _on_reel_cell_clicked_for_operation(self, row, _column):
        """В режиме «Изъять» / «Поместить»: щелчок по строке — сценарий изъятия или возврата на хранение."""
        if self._reels_table_programmatic_update:
            return
        if self.current_operation not in ("withdrawal", "storage"):
            return
        if row < 0:
            return
        series_item = self.reels_table.item(row, 1)
        if not series_item:
            return
        series = series_item.text().strip()
        if not series:
            return
        if self.current_operation == "withdrawal":
            self._prompt_and_withdraw_series_from_table(series)
        else:
            self._prompt_and_place_series_from_table(series)

    def _prompt_and_place_series_from_table(self, series):
        """Режим «Поместить»: по строке — сообщение если уже на хранении или возврат изъятой."""
        coil = self.db_manager.get_coil_by_series(series)
        if not coil:
            QMessageBox.warning(self, "Ошибка", "Катушка не найдена в базе данных")
            return

        status = coil[8]
        if status == "На хранении":
            QMessageBox.information(self, "Помещение", "Катушка на хранении")
            return

        if status == "Изъято":
            reply = QMessageBox.question(
                self,
                "Помещение",
                "Поместить катушку на хранение?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

            storage_date = datetime.now().strftime("%Y-%m-%d")
            success, message = self.db_manager.set_coil_to_storage(series, storage_date)
            if success:
                QMessageBox.information(self, "Помещение", message)
                self.reels_table.clearSelection()
                self.load_nomenclature_tree()
                self.show_all_reels()
                self.statusbar.showMessage("Катушка помещена на хранение", 3000)
            else:
                QMessageBox.warning(self, "Ошибка", message)
            return

        QMessageBox.information(
            self,
            "Помещение",
            f"Для катушки со статусом «{status}» помещение по щелчку в таблице недоступно. Используйте «Сканировать».",
        )

    def _prompt_and_withdraw_series_from_table(self, series):
        coil = self.db_manager.get_coil_by_series(series)
        if not coil:
            QMessageBox.warning(self, "Ошибка", "Катушка не найдена в базе данных")
            return

        if coil[8] != "На хранении":
            QMessageBox.information(
                self,
                "Изъятие",
                f"Катушка {series} не на хранении (текущий статус: {coil[8]}).",
            )
            return

        can_withdraw, msg = self.db_manager.can_withdraw_coil(series)
        if not can_withdraw:
            if not resolve_after_failed_can_withdraw(
                self, self.db_manager, self.current_user, msg
            ):
                return

        extra = ""
        expiry_date_str = coil[5]
        if expiry_date_str:
            try:
                exp = datetime.strptime(expiry_date_str, "%Y-%m-%d").date()
                if exp < datetime.now().date():
                    extra = f"Внимание: срок годности истёк ({expiry_date_str}).\n\n"
            except ValueError:
                pass

        part = coil[3] or "—"
        reply = QMessageBox.question(
            self,
            "Изъятие катушки",
            f"{extra}Изъять катушку?\n\nСерия: {series}\nНоменклатура: {part}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        withdrawal_date = datetime.now().strftime("%Y-%m-%d")
        success, message = self.db_manager.withdraw_coil(series, withdrawal_date)
        if success:
            QMessageBox.information(self, "Изъятие", "Катушка изъята из шкафа")
            self.reels_table.clearSelection()
            self.load_nomenclature_tree()
            self.show_all_reels()
            self.statusbar.showMessage("Катушка успешно изъята", 3000)
        else:
            QMessageBox.warning(self, "Ошибка", message)

    def set_operation(self, operation_type: Optional[str]) -> None:
        self.current_operation = operation_type
        if operation_type == "storage":
            self.statusbar.showMessage(
                "Режим: Помещение — для изъятой катушки щёлкните по строке в таблице; новая — кнопка «Сканировать»"
            )
        elif operation_type == "withdrawal":
            self.statusbar.showMessage(
                "Режим: Изъятие — щёлкните по строке катушки в таблице или используйте «Сканировать» / «Отметить изъятие»"
            )
        else:
            self.statusbar.showMessage("Режим операции не выбран. Включите «Поместить» или «Изъять».", 5000)

    def start_operation(self, operation_type: str) -> None:
        if operation_type == "storage":
            self._set_operation_toolbar_checked(True, False)
        else:
            self._set_operation_toolbar_checked(False, True)
        self.set_operation(operation_type)
        self.start_scan()

    def start_scan(self):
        if self.current_operation not in ("storage", "withdrawal"):
            QMessageBox.information(
                self,
                "Режим не выбран",
                "Сначала на панели включите «Поместить» или «Изъять», затем нажмите «Сканировать».",
            )
            return
        dialog = ScanDialog(self.db_manager, self.current_operation, self, self.current_user)
        if dialog.exec_():
            self.refresh_data()
            if self.current_operation == "storage":
                self.statusbar.showMessage("Катушка успешно помещена в шкаф", 3000)
            else:
                self.statusbar.showMessage("Катушка успешно изъята", 3000)

    def load_nomenclature_tree(self):
        self.nomenclature_tree.clear()

        nomenclature_items = self.db_manager.get_all_nomenclature()
        for item in nomenclature_items:
            tree_item = QTreeWidgetItem([str(item[1]), str(item[2] or "")])
            tree_item.setData(0, Qt.UserRole, item[0])
            self.nomenclature_tree.addTopLevelItem(tree_item)

        self.update_stats()

    def update_stats(self):
        reels = self.db_manager.get_all_reels()
        total = len(reels)

        storage_count = 0
        withdrawn_count = 0
        expired_count = 0

        current_date = datetime.now().date()

        for coil in reels:
            if coil[8] == "На хранении":
                storage_count += 1
                if coil[5]:
                    try:
                        expiry_date = datetime.strptime(coil[5], "%Y-%m-%d").date()
                        if expiry_date < current_date:
                            expired_count += 1
                    except ValueError:
                        pass
            elif coil[8] == "Изъято":
                withdrawn_count += 1

        self.stats_label.setText(f"Всего катушек: {total}")
        self.stats_storage_label.setText(f"На хранении: {storage_count}")
        self.stats_withdrawn_label.setText(f"Изъято: {withdrawn_count}")
        self.stats_expired_label.setText(f"Просрочено: {expired_count}")

    def on_nomenclature_selected(self, item):
        nomenclature_id = item.data(0, Qt.UserRole)
        reels = self.db_manager.get_reels_by_nomenclature(nomenclature_id)
        self.populate_reels_table(reels)

    def on_coil_double_click(self, item):
        row = item.row()
        series = self.reels_table.item(row, 1).text()
        coil = self.db_manager.get_coil_by_series(series)

        if coil:
            info_text = f"""
            <b>Серия:</b> {coil[1]}<br>
            <b>Номенклатура:</b> {coil[3] or 'Не указана'}<br>
            <b>Код УПП:</b> {coil[2] or 'Нет'}<br>
            <b>Дата годности:</b> {coil[5] or 'Не указана'}<br>
            <b>Дата помещения:</b> {coil[6] or 'Не указана'}<br>
            <b>Дата изъятия:</b> {coil[7] or 'Не изъята'}<br>
            <b>Статус:</b> {coil[8]}
            """
            QMessageBox.information(self, "Информация о катушке", info_text)

    def show_all_reels(self):
        reels = self.db_manager.get_all_reels()
        self.populate_reels_table(reels)

    def import_reels_database(self):
        try:
            filepath = "reels_database.xlsx"
            if not os.path.isfile(filepath):
                filepath, _ = QFileDialog.getOpenFileName(
                    self,
                    "Выберите файл Excel с катушками",
                    "",
                    "Excel Files (*.xlsx *.xls)",
                )
                if not filepath:
                    return

            imported, skipped, message = self.db_manager.import_reels_database(filepath)
            QMessageBox.information(
                self,
                "Импорт завершен",
                f"{message}\n\nУспешно импортировано: {imported}\nПропущено: {skipped}",
            )
            self.refresh_data()
            self._show_drying_reminders_if_needed()
        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка импорта", f"Не удалось импортировать данные: {str(e)}"
            )

    def export_to_excel(self):
        filepath, _ = QFileDialog.getSaveFileName(
            self, "Сохранить как", "reels_export.xlsx", "Excel Files (*.xlsx)"
        )

        if filepath:
            success, message = self.db_manager.export_to_excel(filepath)
            if success:
                QMessageBox.information(self, "Экспорт", message)
            else:
                QMessageBox.warning(
                    self, "Ошибка", f"Не удалось экспортировать данные: {message}"
                )

    def edit_coil(self):
        if not (self.current_user.get("can_edit") or self.current_user.get("is_admin")):
            QMessageBox.warning(
                self, "Недостаточно прав", "У вас нет прав на редактирование катушек"
            )
            return

        selected_row = self.reels_table.currentRow()
        if selected_row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите катушку для редактирования")
            return

        series = self.reels_table.item(selected_row, 1).text()
        coil = self.db_manager.get_coil_by_series(series)

        if not coil:
            QMessageBox.warning(self, "Ошибка", "Катушка не найдена")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(f"Редактирование катушки {series}")
        layout = QVBoxLayout(dialog)

        form_layout = QFormLayout()

        series_edit = QLineEdit(series)
        series_edit.setReadOnly(True)
        form_layout.addRow("Серия:", series_edit)

        part_number_edit = QLineEdit(coil[3] or "")
        form_layout.addRow("Номенклатура:", part_number_edit)

        upp_code_edit = QLineEdit(coil[2] or "")
        form_layout.addRow("Код УПП:", upp_code_edit)

        expiry_date_edit = QDateEdit()
        expiry_date_edit.setCalendarPopup(True)
        if coil[5]:
            qd = QDate.fromString(str(coil[5]), "yyyy-MM-dd")
            if qd.isValid():
                expiry_date_edit.setDate(qd)
            else:
                expiry_date_edit.setDate(QDate.currentDate())
        else:
            expiry_date_edit.setDate(QDate.currentDate())
        form_layout.addRow("Дата годности:", expiry_date_edit)

        layout.addLayout(form_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if not dialog.exec_():
            return

        part_number = part_number_edit.text().strip()
        if not part_number:
            QMessageBox.warning(self, "Ошибка", "Номенклатурный номер не может быть пустым")
            return

        expiry_str = expiry_date_edit.date().toString("yyyy-MM-dd")
        success, message = self.db_manager.update_coil_by_series(
            series, part_number, upp_code_edit.text().strip(), expiry_str
        )
        if success:
            QMessageBox.information(self, "Успех", message)
            self.load_nomenclature_tree()
            self.show_all_reels()
        else:
            QMessageBox.warning(self, "Ошибка", message)

    def delete_coil(self):
        if not (self.current_user.get("can_delete") or self.current_user.get("is_admin")):
            QMessageBox.warning(
                self, "Недостаточно прав", "У вас нет прав на удаление катушек"
            )
            return

        selected_row = self.reels_table.currentRow()
        if selected_row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите катушку для удаления")
            return

        series = self.reels_table.item(selected_row, 1).text()

        reply = QMessageBox.question(
            self,
            "Подтверждение",
            f"Удалить катушку с серией {series}?\n\nЭто действие нельзя отменить!",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if reply == QMessageBox.Yes:
            success, message = self.db_manager.delete_coil_by_series(series)
            if success:
                QMessageBox.information(self, "Удаление", message)
                self.refresh_data()
                self._show_drying_reminders_if_needed()
            else:
                QMessageBox.warning(self, "Ошибка", message)

    def open_nomenclature_dialog(self):
        dialog = NomenclatureDialog(self.db_manager, self)
        if dialog.exec_():
            self.load_nomenclature_tree()

    def open_users_dialog(self):
        if not self.current_user.get("is_admin"):
            QMessageBox.warning(
                self, "Недостаточно прав", "Только администратор может управлять пользователями"
            )
            return

        dialog = UsersDialog(self.db_manager, self)
        dialog.exec_()

    def _focus_reels_search(self):
        self.search_series_input.setFocus()
        self.search_series_input.selectAll()

    def run_reels_search(self):
        series_q = self.search_series_input.text().strip()
        part_q = self.search_part_input.text().strip()
        if not series_q and not part_q:
            QMessageBox.warning(self, "Ошибка", "Введите серию и/или номенклатуру для поиска")
            return
        results = self.db_manager.search_reels(series_q, part_q)
        self.populate_reels_table(results)
        self.update_stats()
        n = len(results)
        self.statusbar.showMessage(f"Найдено записей: {n}", 5000)
        if n == 0:
            QMessageBox.information(self, "Поиск", "Ничего не найдено")

    def clear_reels_search(self):
        self.search_series_input.clear()
        self.search_part_input.clear()
        self.show_all_reels()
        self.update_stats()
        self.statusbar.showMessage("Показаны все катушки", 2000)

    def refresh_data(self):
        self._reels_table_programmatic_update = True
        try:
            self.load_nomenclature_tree()
            self.reels_table.clearContents()
            self.reels_table.setRowCount(0)
        finally:
            self._reels_table_programmatic_update = False
        self.statusbar.showMessage("Данные обновлены", 2000)

    def refresh_data_and_drying_reminders(self):
        self.refresh_data()
        self._show_drying_reminders_if_needed()

    def _show_drying_reminders_if_needed(self):
        coils = self.db_manager.get_coils_needing_drying_place_reminder()
        if not coils:
            return
        lines = [
            f'Поместите катушку «{series}», код УПП «{upp or "не указан"}» на просушку!'
            for series, upp in coils
        ]
        QMessageBox.warning(
            self,
            "Просушка",
            "Следующие катушки изъяты более 24 часов назад:\n\n" + "\n\n".join(lines),
        )

    def show_about(self):
        QMessageBox.about(
            self,
            "О программе",
            "Система учета катушек с компонентами\n\n"
            "Версия 3.1\n\n"
            "Основные функции:\n"
            "• Учет катушек с DataMatrix кодами\n"
            "• Два режима работы: помещение и изъятие\n"
            "• Ограничение изъятия в течение 24 ч после помещения на хранение\n"
            "• Проверка сроков годности при изъятии\n"
            "• Импорт и экспорт Excel\n"
            "• Управление номенклатурой и пользователями\n"
            "• Поиск по серии и номенклатуре в главном окне, редактирование катушек\n\n"
            "© 2024 Все права защищены",
        )

    def closeEvent(self, event):
        reply = QMessageBox.question(
            self,
            "Выход",
            "Закрыть приложение?\n\nДанные катушек сохранены в базе на диске.",
            QMessageBox.Yes | QMessageBox.No,
        )

        if reply == QMessageBox.Yes:
            self.db_manager.conn.close()
            event.accept()
        else:
            event.ignore()
