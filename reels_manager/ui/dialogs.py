from datetime import datetime

from PyQt5.QtCore import QDate, QRegularExpression, Qt
from PyQt5.QtGui import QRegularExpressionValidator
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QDateEdit,
)

from reels_manager.db.database import DatabaseManager, WITHDRAW_24H_RESTRICTION_MESSAGE


def resolve_after_failed_can_withdraw(parent, db_manager: DatabaseManager, current_user: dict, msg: str) -> bool:
    """
    После can_withdraw_coil == False: для ограничения 24 ч — обход для админа или подтверждение
    инженера-технолога; иначе показать msg и вернуть False.
    """
    if msg != WITHDRAW_24H_RESTRICTION_MESSAGE:
        QMessageBox.warning(parent, "Изъятие", msg)
        return False
    if current_user.get("is_admin"):
        return True
    return _prompt_operator_early_withdraw_and_admin_auth(parent, db_manager)


def _prompt_operator_early_withdraw_and_admin_auth(parent, db_manager: DatabaseManager) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle("Изъятие")
    box.setIcon(QMessageBox.Warning)
    box.setText(
        "Нельзя изъять катушку ранее чем через 24 часа после помещения на хранение. "
        "Позовите инженера-технолога"
    )
    box.setStandardButtons(QMessageBox.Ok)
    btn_confirm = box.addButton("Подтвердить изъятие", QMessageBox.AcceptRole)
    box.setDefaultButton(QMessageBox.Ok)
    box.exec_()
    if box.clickedButton() != btn_confirm:
        return False
    auth = AdminTechnologistAuthDialog(db_manager, parent)
    return auth.exec_() == QDialog.Accepted


class AdminTechnologistAuthDialog(QDialog):
    """Повторный вход пользователя с правами администратора для подтверждения изъятия."""

    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.setWindowTitle("Подтверждение инженера-технолога")
        self.setModal(True)
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Логин")
        form_layout.addRow("Пользователь:", self.username_input)
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setPlaceholderText("Пароль")
        form_layout.addRow("Пароль:", self.password_input)
        layout.addLayout(form_layout)
        layout.addWidget(
            QLabel("Введите логин и пароль учётной записи администратора (инженер-технолог).")
        )
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._try_auth)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _try_auth(self):
        username = self.username_input.text().strip()
        password = self.password_input.text()
        if not username or not password:
            QMessageBox.warning(self, "Ошибка", "Введите имя пользователя и пароль")
            return
        user = self.db_manager.authenticate_user(username, password)
        if not user or not user.get("is_admin"):
            QMessageBox.warning(
                self,
                "Ошибка",
                "Неверные данные или у пользователя нет прав администратора.",
            )
            return
        self.accept()


class ScanDialog(QDialog):
    """Диалог сканирования катушки"""

    def __init__(self, db_manager, operation_type, parent=None, current_user=None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.operation_type = operation_type
        self.current_user = current_user if current_user is not None else {}

        if operation_type == "storage":
            self.setWindowTitle("Помещение катушки в шкаф")
        else:
            self.setWindowTitle("Изъятие катушки из шкафа")

        self.setModal(True)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        form_layout = QFormLayout()

        self.series_input = QLineEdit()
        self.series_input.setMaxLength(9)
        self.series_input.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"\d{9}"))
        )
        form_layout.addRow("Серия (9 цифр):", self.series_input)

        if self.operation_type == "storage":
            self.part_number_input = QLineEdit()
            form_layout.addRow("Номенклатурный номер:", self.part_number_input)

            self.upp_code_input = QLineEdit()
            form_layout.addRow("Код УПП:", self.upp_code_input)

            self.expiry_date_edit = QDateEdit()
            self.expiry_date_edit.setCalendarPopup(True)
            self.expiry_date_edit.setDate(QDate.currentDate().addYears(1))
            form_layout.addRow("Дата годности:", self.expiry_date_edit)

            self.storage_date_edit = QDateEdit()
            self.storage_date_edit.setCalendarPopup(True)
            self.storage_date_edit.setDate(QDate.currentDate())
            form_layout.addRow("Дата помещения на хранение:", self.storage_date_edit)
        else:
            self.coil_info_label = QLabel("Сканируйте катушку...")
            self.coil_info_label.setWordWrap(True)
            self.coil_info_label.setStyleSheet(
                """
                QLabel {
                    padding: 10px;
                    border: 1px solid #cccccc;
                    border-radius: 4px;
                    background-color: #f9f9f9;
                }
            """
            )
            form_layout.addRow("Информация:", self.coil_info_label)

            self.withdrawal_date_edit = QDateEdit()
            self.withdrawal_date_edit.setCalendarPopup(True)
            self.withdrawal_date_edit.setDate(QDate.currentDate())
            form_layout.addRow("Дата изъятия:", self.withdrawal_date_edit)

        layout.addLayout(form_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.process_operation)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if self.operation_type == "withdrawal":
            self.series_input.textChanged.connect(self.update_coil_info)

    def update_coil_info(self):
        series = self.series_input.text()
        if len(series) == 9:
            coil = self.db_manager.get_coil_by_series(series)
            if coil:
                status = "✓ ГОДЕН" if self.check_expiry(coil[5]) else "✗ ПРОСРОЧЕН"
                color = "green" if self.check_expiry(coil[5]) else "red"
                info_text = f"""
                <b>Серия:</b> {coil[1]}<br>
                <b>Номенклатура:</b> {coil[3] or 'Не указана'}<br>
                <b>Код УПП:</b> {coil[2] or 'Нет'}<br>
                <b>Дата годности:</b> {coil[5] or 'Не указана'}<br>
                <b>Статус годности:</b> <span style="color: {color}">{status}</span>
                """
                self.coil_info_label.setText(info_text)
            else:
                self.coil_info_label.setText("Катушка не найдена в базе данных")
        else:
            self.coil_info_label.setText("Введите 9 цифр серии...")

    def check_expiry(self, expiry_date_str):
        if not expiry_date_str:
            return True

        try:
            expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d").date()
            return expiry_date >= datetime.now().date()
        except ValueError:
            return True

    def process_operation(self):
        series = self.series_input.text()

        if len(series) != 9:
            QMessageBox.warning(self, "Ошибка", "Серия должна содержать ровно 9 цифр")
            return

        if self.operation_type == "storage":
            self.process_storage(series)
        else:
            self.process_withdrawal(series)

    def process_storage(self, series):
        part_number = self.part_number_input.text()
        upp_code = self.upp_code_input.text()
        expiry_date = self.expiry_date_edit.date().toString("yyyy-MM-dd")
        storage_date = self.storage_date_edit.date().toString("yyyy-MM-dd")

        if self.db_manager.check_series_exists(series):
            success, message = self.db_manager.set_coil_to_storage(series, storage_date)
            if success:
                QMessageBox.information(self, "Успех", message)
                self.accept()
            else:
                QMessageBox.warning(self, "Ошибка", message)
            return

        if not part_number.strip():
            QMessageBox.warning(self, "Ошибка", "Введите номенклатурный номер")
            return

        nomenclature = self.db_manager.get_nomenclature_by_part_number(part_number.strip())
        if not nomenclature:
            reply = QMessageBox.question(
                self,
                "Номенклатура не найдена",
                f"Номенклатурный номер {part_number} не найден. Создать?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                nomenclature_id = self.db_manager.add_nomenclature(
                    part_number.strip(), upp_code, ""
                )
                if not nomenclature_id:
                    QMessageBox.warning(self, "Ошибка", "Не удалось создать номенклатуру")
                    return
            else:
                return
        else:
            nomenclature_id = nomenclature[0]
            if not upp_code and nomenclature[2]:
                upp_code = nomenclature[2]

        if self.db_manager.add_coil(
            series, nomenclature_id, upp_code, expiry_date, storage_date, "Помещение"
        ):
            QMessageBox.information(
                self, "Успех", "Катушка зарегистрирована и помещена в шкаф"
            )
            self.accept()
        else:
            QMessageBox.warning(self, "Ошибка", "Не удалось добавить катушку")

    def process_withdrawal(self, series):
        coil = self.db_manager.get_coil_by_series(series)
        if not coil:
            QMessageBox.warning(self, "Ошибка", "Катушка не найдена в базе данных")
            return

        can_withdraw, msg = self.db_manager.can_withdraw_coil(series)
        if not can_withdraw:
            if not resolve_after_failed_can_withdraw(
                self, self.db_manager, self.current_user, msg
            ):
                return

        expiry_date_str = coil[5]
        if expiry_date_str:
            try:
                expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d").date()
                current_date = datetime.now().date()

                if expiry_date < current_date:
                    reply = QMessageBox.question(
                        self,
                        "ВНИМАНИЕ! Срок годности истек",
                        f"Срок годности катушки истек {expiry_date_str}!\n\n"
                        f"Вы уверены, что хотите изъять просроченную катушку?\n"
                        f"Серия: {series}\nНоменклатура: {coil[3] or 'Не указана'}",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    if reply == QMessageBox.No:
                        return
            except ValueError:
                pass

        withdrawal_date = self.withdrawal_date_edit.date().toString("yyyy-MM-dd")

        success, message = self.db_manager.withdraw_coil(series, withdrawal_date)
        if success:
            QMessageBox.information(self, "Успех", message)
            self.accept()
        else:
            QMessageBox.warning(self, "Ошибка", message)


class NomenclatureDialog(QDialog):
    """Диалог управления номенклатурой"""

    def __init__(self, db_manager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.setWindowTitle("Управление номенклатурой")
        self.setModal(True)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        form_layout = QFormLayout()

        self.part_number_input = QLineEdit()
        form_layout.addRow("Номенклатурный номер:", self.part_number_input)

        self.upp_code_input = QLineEdit()
        form_layout.addRow("Код УПП:", self.upp_code_input)

        self.description_input = QLineEdit()
        form_layout.addRow("Описание:", self.description_input)

        layout.addLayout(form_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept_nomenclature)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept_nomenclature(self):
        part_number = self.part_number_input.text().strip()
        upp_code = self.upp_code_input.text().strip()
        description = self.description_input.text().strip()

        if not part_number:
            QMessageBox.warning(self, "Ошибка", "Введите номенклатурный номер")
            return

        nom_id = self.db_manager.add_nomenclature(part_number, upp_code, description)
        if nom_id:
            QMessageBox.information(self, "Успех", "Номенклатура добавлена")
            self.accept()
        else:
            QMessageBox.warning(self, "Ошибка", "Такой номенклатурный номер уже существует")


class LoginDialog(QDialog):
    """Диалог входа в систему"""

    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.user = None
        self.setWindowTitle("Вход в систему")
        self.setModal(True)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Имя пользователя")
        form_layout.addRow("Пользователь:", self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setPlaceholderText("Пароль")
        form_layout.addRow("Пароль:", self.password_input)

        layout.addLayout(form_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.try_login)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def try_login(self):
        username = self.username_input.text().strip()
        password = self.password_input.text()

        if not username or not password:
            QMessageBox.warning(self, "Ошибка", "Введите имя пользователя и пароль")
            return

        user = self.db_manager.authenticate_user(username, password)
        if not user:
            QMessageBox.warning(self, "Ошибка", "Неверное имя пользователя или пароль")
            return

        self.user = user
        self.accept()


class UsersDialog(QDialog):
    """Диалог управления пользователями (только для администратора)"""

    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.setWindowTitle("Управление пользователями")
        self.setModal(True)
        self.resize(480, 360)
        self.setup_ui()
        self.load_users()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        self.users_table = QTableWidget()
        self.users_table.setColumnCount(4)
        self.users_table.setHorizontalHeaderLabels(
            ["Пользователь", "Админ", "Может редактировать", "Может удалять"]
        )
        self.users_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.users_table)

        save_btn = QPushButton("Сохранить права")
        save_btn.clicked.connect(self.save_permissions)
        layout.addWidget(save_btn)

        add_group = QGroupBox("Новый пользователь")
        add_layout = QFormLayout()

        self.new_username = QLineEdit()
        add_layout.addRow("Логин:", self.new_username)

        self.new_password = QLineEdit()
        self.new_password.setEchoMode(QLineEdit.Password)
        add_layout.addRow("Пароль:", self.new_password)

        self.new_is_admin = QCheckBox("Администратор")
        self.new_can_edit = QCheckBox("Может редактировать катушки")
        self.new_can_delete = QCheckBox("Может удалять катушки")
        add_layout.addRow(self.new_is_admin)
        add_layout.addRow(self.new_can_edit)
        add_layout.addRow(self.new_can_delete)

        add_btn = QPushButton("Создать пользователя")
        add_btn.clicked.connect(self.create_user)
        add_layout.addRow(add_btn)

        add_group.setLayout(add_layout)
        layout.addWidget(add_group)

    def load_users(self):
        users = self.db_manager.get_all_users()
        self.users_table.setRowCount(len(users))

        for row, user in enumerate(users):
            item_username = QTableWidgetItem(user["username"])
            item_username.setFlags(item_username.flags() ^ Qt.ItemIsEditable)
            self.users_table.setItem(row, 0, item_username)

            chk_admin = QCheckBox()
            chk_admin.setChecked(user["is_admin"])
            self.users_table.setCellWidget(row, 1, chk_admin)

            chk_edit = QCheckBox()
            chk_edit.setChecked(user["can_edit"])
            self.users_table.setCellWidget(row, 2, chk_edit)

            chk_delete = QCheckBox()
            chk_delete.setChecked(user["can_delete"])
            self.users_table.setCellWidget(row, 3, chk_delete)

            item_username.setData(Qt.UserRole, user["id"])

    def save_permissions(self):
        rows = self.users_table.rowCount()
        for row in range(rows):
            item_username = self.users_table.item(row, 0)
            user_id = item_username.data(Qt.UserRole)

            chk_admin = self.users_table.cellWidget(row, 1)
            chk_edit = self.users_table.cellWidget(row, 2)
            chk_delete = self.users_table.cellWidget(row, 3)

            success, message = self.db_manager.update_user_permissions(
                user_id,
                chk_admin.isChecked(),
                chk_edit.isChecked(),
                chk_delete.isChecked(),
            )
            if not success:
                QMessageBox.warning(self, "Ошибка", f"{item_username.text()}: {message}")
                return

        QMessageBox.information(self, "Успех", "Права пользователей сохранены")

    def create_user(self):
        username = self.new_username.text().strip()
        password = self.new_password.text()

        if not username or not password:
            QMessageBox.warning(self, "Ошибка", "Укажите логин и пароль")
            return

        success, message = self.db_manager.create_user(
            username,
            password,
            self.new_is_admin.isChecked(),
            self.new_can_edit.isChecked(),
            self.new_can_delete.isChecked(),
        )
        if success:
            QMessageBox.information(self, "Успех", message)
            self.new_username.clear()
            self.new_password.clear()
            self.new_is_admin.setChecked(False)
            self.new_can_edit.setChecked(False)
            self.new_can_delete.setChecked(False)
            self.load_users()
        else:
            QMessageBox.warning(self, "Ошибка", message)
