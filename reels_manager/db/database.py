import hashlib
import re
import sqlite3
from datetime import datetime, timedelta

import pandas as pd


def _parse_scan_datetime(scan_timestamp_str, storage_date_str):
    """Восстановить момент последнего помещения на хранение для правила 24 ч."""
    if scan_timestamp_str:
        s = str(scan_timestamp_str).strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                return datetime.strptime(s[:26], fmt)
            except ValueError:
                continue
        try:
            iso = s.replace("Z", "").split("+")[0].strip()
            if "T" in iso:
                return datetime.fromisoformat(iso)
            if len(iso) >= 19:
                return datetime.fromisoformat(iso[:19])
        except ValueError:
            pass

    if storage_date_str:
        try:
            return datetime.strptime(str(storage_date_str), "%Y-%m-%d")
        except ValueError:
            pass
    return None


def _parse_db_timestamp(ts_str):
    """Разобрать TIMESTAMP SQLite или строку с датой/временем в datetime."""
    if ts_str is None:
        return None
    s = str(ts_str).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(s[:26], fmt)
        except ValueError:
            continue
    try:
        iso = s.replace("Z", "").split("+")[0].strip()
        if "T" in iso:
            return datetime.fromisoformat(iso.replace("T", " ", 1)[:26])
    except ValueError:
        pass
    try:
        if len(s) >= 10:
            return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        pass
    return None


WITHDRAW_24H_RESTRICTION_MESSAGE = (
    "Катушку нельзя изъять ранее чем через 24 часа после помещения на хранение"
)


class DatabaseManager:
    """Менеджер базы данных"""

    def __init__(self):
        self.conn = sqlite3.connect("reels_database.db")
        self.check_and_update_database()
        self.create_tables()

    def hash_password(self, password: str) -> str:
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    def check_and_update_database(self):
        cursor = self.conn.cursor()

        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='nomenclature'"
        )
        if cursor.fetchone():
            cursor.execute("PRAGMA table_info(nomenclature)")
            columns = [column[1] for column in cursor.fetchall()]

            if "upp_code" not in columns:
                cursor.execute("ALTER TABLE nomenclature ADD COLUMN upp_code TEXT")
                print("Добавлен столбец upp_code в таблицу nomenclature")

            if "description" not in columns:
                cursor.execute("ALTER TABLE nomenclature ADD COLUMN description TEXT")
                print("Добавлен столбец description в таблицу nomenclature")

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reels'")
        if cursor.fetchone():
            cursor.execute("PRAGMA table_info(reels)")
            columns = [column[1] for column in cursor.fetchall()]

            if "upp_code" not in columns:
                cursor.execute("ALTER TABLE reels ADD COLUMN upp_code TEXT")
                print("Добавлен столбец upp_code в таблицу reels")

            if "expiry_date" not in columns:
                cursor.execute("ALTER TABLE reels ADD COLUMN expiry_date TEXT")
                print("Добавлен столбец expiry_date в таблицу reels")

            if "storage_date" not in columns:
                cursor.execute("ALTER TABLE reels ADD COLUMN storage_date TEXT")
                print("Добавлен столбец storage_date в таблицу reels")

            if "withdrawal_date" not in columns:
                cursor.execute("ALTER TABLE reels ADD COLUMN withdrawal_date TEXT")
                print("Добавлен столбец withdrawal_date в таблицу reels")

            if "status" not in columns:
                cursor.execute(
                    "ALTER TABLE reels ADD COLUMN status TEXT DEFAULT 'На хранении'"
                )
                print("Добавлен столбец status в таблицу reels")

        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='operations'"
        )
        if not cursor.fetchone():
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS operations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    coil_id INTEGER,
                    operation_type TEXT,
                    operation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    user_note TEXT,
                    FOREIGN KEY (coil_id) REFERENCES reels(id)
                )
            """
            )
            print("Создана таблица operations")

        self.conn.commit()

    def create_tables(self):
        cursor = self.conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS nomenclature (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                part_number TEXT UNIQUE NOT NULL,
                upp_code TEXT,
                description TEXT,
                created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS reels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                series TEXT UNIQUE NOT NULL,
                nomenclature_id INTEGER,
                upp_code TEXT,
                expiry_date TEXT,
                storage_date TEXT,
                withdrawal_date TEXT,
                scan_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'На хранении',
                FOREIGN KEY (nomenclature_id) REFERENCES nomenclature(id)
            )
        """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS operations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                coil_id INTEGER,
                operation_type TEXT,
                operation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                user_note TEXT,
                FOREIGN KEY (coil_id) REFERENCES reels(id)
            )
        """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                can_edit INTEGER NOT NULL DEFAULT 0,
                can_delete INTEGER NOT NULL DEFAULT 0,
                created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
        )

        cursor.execute("SELECT COUNT(*) FROM users WHERE is_admin = 1")
        admin_count = cursor.fetchone()[0]
        if admin_count == 0:
            default_pass = self.hash_password("admin")
            cursor.execute(
                """INSERT INTO users (username, password_hash, is_admin, can_edit, can_delete)
                   VALUES (?, ?, 1, 1, 1)""",
                ("admin", default_pass),
            )
            print("Создан пользователь admin с паролем 'admin'. Рекомендуется изменить его.")

        self.conn.commit()

    def authenticate_user(self, username: str, password: str):
        cursor = self.conn.cursor()
        password_hash = self.hash_password(password)
        cursor.execute(
            """SELECT id, username, is_admin, can_edit, can_delete
               FROM users
               WHERE username = ? AND password_hash = ?""",
            (username, password_hash),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "username": row[1],
            "is_admin": bool(row[2]),
            "can_edit": bool(row[3]),
            "can_delete": bool(row[4]),
        }

    def get_all_users(self):
        cursor = self.conn.cursor()
        cursor.execute(
            """SELECT id, username, is_admin, can_edit, can_delete
               FROM users
               ORDER BY username"""
        )
        users = []
        for row in cursor.fetchall():
            users.append(
                {
                    "id": row[0],
                    "username": row[1],
                    "is_admin": bool(row[2]),
                    "can_edit": bool(row[3]),
                    "can_delete": bool(row[4]),
                }
            )
        return users

    def create_user(
        self, username: str, password: str, is_admin: bool, can_edit: bool, can_delete: bool
    ):
        cursor = self.conn.cursor()
        try:
            password_hash = self.hash_password(password)
            cursor.execute(
                """INSERT INTO users (username, password_hash, is_admin, can_edit, can_delete)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    username,
                    password_hash,
                    int(is_admin),
                    int(can_edit),
                    int(can_delete),
                ),
            )
            self.conn.commit()
            return True, "Пользователь создан"
        except sqlite3.IntegrityError:
            return False, "Пользователь с таким именем уже существует"
        except Exception as e:
            return False, str(e)

    def update_user_permissions(
        self, user_id: int, is_admin: bool, can_edit: bool, can_delete: bool
    ):
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """UPDATE users
                   SET is_admin = ?, can_edit = ?, can_delete = ?
                   WHERE id = ?""",
                (int(is_admin), int(can_edit), int(can_delete), user_id),
            )
            self.conn.commit()
            return True, "Права пользователя обновлены"
        except Exception as e:
            return False, str(e)

    def add_nomenclature(self, part_number, upp_code, description):
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """INSERT INTO nomenclature (part_number, upp_code, description)
                   VALUES (?, ?, ?)""",
                (part_number, upp_code, description),
            )
            self.conn.commit()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None

    def add_coil(
        self,
        series,
        nomenclature_id,
        upp_code=None,
        expiry_date=None,
        storage_date=None,
        operation_type="Помещение",
    ):
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """INSERT INTO reels (series, nomenclature_id, upp_code,
                   expiry_date, storage_date, withdrawal_date, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    series,
                    nomenclature_id,
                    upp_code,
                    expiry_date,
                    storage_date,
                    None,
                    "На хранении" if operation_type == "Помещение" else "Изъято",
                ),
            )
            coil_id = cursor.lastrowid

            cursor.execute(
                """INSERT INTO operations (coil_id, operation_type)
                   VALUES (?, ?)""",
                (coil_id, operation_type),
            )

            self.conn.commit()
            return coil_id
        except sqlite3.IntegrityError:
            return None

    def normalize_series(self, raw_value):
        if pd.isna(raw_value):
            return ""

        series = str(raw_value).strip().replace(" ", "")
        if series.endswith(".0") and series[:-2].isdigit():
            series = series[:-2]
        return series

    def withdraw_coil(self, series, withdrawal_date):
        cursor = self.conn.cursor()

        try:
            cursor.execute(
                """SELECT id, status
                   FROM reels
                   WHERE series = ?""",
                (series,),
            )
            row = cursor.fetchone()
            if not row:
                return False, "Катушка не найдена"

            coil_id, status = row
            if status != "На хранении":
                return False, "Катушка уже изъята"

            cursor.execute(
                """UPDATE reels
                   SET withdrawal_date = ?, status = 'Изъято'
                   WHERE id = ?""",
                (withdrawal_date, coil_id),
            )

            if cursor.rowcount > 0:
                cursor.execute(
                    """INSERT INTO operations (coil_id, operation_type)
                       VALUES (?, 'Изъятие')""",
                    (coil_id,),
                )

                self.conn.commit()
                return True, "Катушка успешно изъята"
            return False, "Катушка не найдена"
        except Exception as e:
            return False, str(e)

    def set_coil_to_storage(self, series, storage_date):
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """UPDATE reels
                   SET storage_date = ?, withdrawal_date = NULL,
                       status = 'На хранении',
                       scan_date = CURRENT_TIMESTAMP
                   WHERE series = ?""",
                (storage_date, series),
            )

            if cursor.rowcount == 0:
                return False, "Катушка не найдена"

            cursor.execute("SELECT id FROM reels WHERE series = ?", (series,))
            row = cursor.fetchone()
            if not row:
                return False, "Катушка не найдена"
            coil_id = row[0]

            cursor.execute(
                """INSERT INTO operations (coil_id, operation_type)
                   VALUES (?, 'Помещение')""",
                (coil_id,),
            )

            self.conn.commit()
            return True, "Катушка переведена в статус 'На хранении'"
        except Exception as e:
            return False, str(e)

    def can_withdraw_coil(self, series):
        cursor = self.conn.cursor()
        cursor.execute(
            """SELECT storage_date, scan_date, status
               FROM reels
               WHERE series = ?""",
            (series,),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Катушка не найдена"

        storage_date_str, scan_timestamp_str, status = row

        if status != "На хранении":
            return True, ""

        last_storage = _parse_scan_datetime(scan_timestamp_str, storage_date_str)

        if last_storage is None:
            return True, ""

        if datetime.now() - last_storage < timedelta(hours=24):
            return (False, WITHDRAW_24H_RESTRICTION_MESSAGE)

        return True, ""

    def get_last_withdrawal_datetime(self, coil_id):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT MAX(operation_date) FROM operations
            WHERE coil_id = ? AND operation_type = 'Изъятие'
            """,
            (coil_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return _parse_db_timestamp(row[0])

    def is_expiry_date_passed(self, expiry_date_str):
        """Срок годности по календарной дате считается просроченным, если раньше сегодняшнего дня."""
        if not expiry_date_str:
            return False
        try:
            exp = datetime.strptime(str(expiry_date_str), "%Y-%m-%d").date()
            return exp < datetime.now().date()
        except ValueError:
            return False

    def is_withdrawn_over_24h(self, coil_id, withdrawal_date, status):
        """Изъятие более 24 ч: только для статуса «Изъято», по журналу или по дате изъятия."""
        if status != "Изъято":
            return False
        ts = self.get_last_withdrawal_datetime(coil_id)
        if ts is None and withdrawal_date:
            ts = _parse_db_timestamp(withdrawal_date)
        if ts is None:
            return False
        return datetime.now() - ts > timedelta(hours=24)

    def reel_indicator_state(self, coil_row):
        """
        Цветовая индикация строки катушки (как в get_all_reels / search_reels).
        green — на хранении, без просрочек; yellow — изъято, без просрочек;
        red — просрочена дата годности и/или изъятие более 24 ч.
        """
        coil_id = coil_row[0]
        expiry_str = coil_row[5]
        withdrawal_date = coil_row[7]
        status = coil_row[8]
        if self.is_expiry_date_passed(expiry_str) or self.is_withdrawn_over_24h(
            coil_id, withdrawal_date, status
        ):
            return "red"
        if status == "На хранении":
            return "green"
        if status == "Изъято":
            return "yellow"
        return "green"

    def get_coils_needing_drying_place_reminder(self):
        """
        Катушки со статусом «Изъято», с момента изъятия прошло более 24 часов.
        Время изъятия — по последней записи «Изъятие» в operations; если её нет — по дате withdrawal_date.
        """
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT c.id, c.series, IFNULL(c.upp_code, ''), c.withdrawal_date
            FROM reels c
            WHERE c.status = 'Изъято'
            """
        )
        rows = cursor.fetchall()
        overdue = []
        for coil_id, series, upp, wd in rows:
            if self.is_withdrawn_over_24h(coil_id, wd, "Изъято"):
                overdue.append((series, upp or ""))
        return overdue

    def delete_coil_by_series(self, series):
        cursor = self.conn.cursor()
        try:
            cursor.execute("SELECT id FROM reels WHERE series = ?", (series,))
            result = cursor.fetchone()
            if not result:
                return False, "Катушка не найдена"

            coil_id = result[0]

            cursor.execute("DELETE FROM operations WHERE coil_id = ?", (coil_id,))
            cursor.execute("DELETE FROM reels WHERE id = ?", (coil_id,))

            self.conn.commit()
            return True, "Катушка удалена"
        except Exception as e:
            return False, str(e)

    def get_coil_by_series(self, series):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT
                c.id, c.series, c.upp_code,
                n.part_number, n.description,
                c.expiry_date, c.storage_date, c.withdrawal_date,
                c.status, c.nomenclature_id
            FROM reels c
            LEFT JOIN nomenclature n ON c.nomenclature_id = n.id
            WHERE c.series = ?
        """,
            (series,),
        )
        return cursor.fetchone()

    def update_coil_by_series(self, series, part_number, upp_code, expiry_date):
        """Обновить номенклатуру привязки, код УПП и дату годности катушки."""
        part_number = (part_number or "").strip()
        if not part_number:
            return False, "Укажите номенклатурный номер"

        cursor = self.conn.cursor()
        cursor.execute("SELECT id FROM reels WHERE series = ?", (series,))
        if not cursor.fetchone():
            return False, "Катушка не найдена"

        nomenclature = self.get_nomenclature_by_part_number(part_number)
        if nomenclature:
            nomenclature_id = nomenclature[0]
        else:
            nomenclature_id = self.add_nomenclature(part_number, "", "")
            if not nomenclature_id:
                return False, "Не удалось создать номенклатуру"

        upp_val = (upp_code or "").strip() or None
        exp_val = (expiry_date or "").strip() or None

        try:
            cursor.execute(
                """UPDATE reels
                   SET nomenclature_id = ?, upp_code = ?, expiry_date = ?
                   WHERE series = ?""",
                (nomenclature_id, upp_val, exp_val, series),
            )
            self.conn.commit()
            return True, "Данные катушки сохранены"
        except Exception as e:
            return False, str(e)

    def search_reels(self, series_substring="", part_substring=""):
        """Поиск по подстроке серии и/или номенклатуры (LIKE, без учёта регистра для ASCII)."""
        series_substring = (series_substring or "").strip()
        part_substring = (part_substring or "").strip()
        if not series_substring and not part_substring:
            return []

        cursor = self.conn.cursor()
        query = """
            SELECT
                c.id, c.series, c.upp_code,
                n.part_number, n.description,
                c.expiry_date, c.storage_date, c.withdrawal_date,
                c.status
            FROM reels c
            LEFT JOIN nomenclature n ON c.nomenclature_id = n.id
            WHERE 1=1
        """
        params = []
        if series_substring:
            query += " AND c.series LIKE ?"
            params.append(f"%{series_substring}%")
        if part_substring:
            query += " AND IFNULL(n.part_number, '') LIKE ?"
            params.append(f"%{part_substring}%")
        query += " ORDER BY c.id"

        cursor.execute(query, params)
        return cursor.fetchall()

    def get_all_nomenclature(self):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT id, part_number, upp_code, description
            FROM nomenclature
            ORDER BY part_number
        """
        )
        return cursor.fetchall()

    def get_reels_by_nomenclature(self, nomenclature_id):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT
                c.id, c.series, c.upp_code,
                n.part_number, n.description,
                c.expiry_date, c.storage_date, c.withdrawal_date,
                c.status
            FROM reels c
            LEFT JOIN nomenclature n ON c.nomenclature_id = n.id
            WHERE c.nomenclature_id = ?
            ORDER BY c.storage_date DESC, c.series
        """,
            (nomenclature_id,),
        )
        return cursor.fetchall()

    def get_all_reels(self):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT
                c.id, c.series, c.upp_code,
                n.part_number, n.description,
                c.expiry_date, c.storage_date, c.withdrawal_date,
                c.status
            FROM reels c
            LEFT JOIN nomenclature n ON c.nomenclature_id = n.id
            ORDER BY c.id
        """
        )
        return cursor.fetchall()

    def check_series_exists(self, series):
        cursor = self.conn.cursor()
        cursor.execute("SELECT id FROM reels WHERE series = ?", (series,))
        return cursor.fetchone() is not None

    def get_nomenclature_by_part_number(self, part_number):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT id, part_number, upp_code, description
            FROM nomenclature
            WHERE part_number = ?
        """,
            (part_number,),
        )
        return cursor.fetchone()

    def import_reels_database(self, filepath):
        try:
            df = pd.read_excel(filepath)

            required_columns = ["Серия", "Номенклатура"]
            for col in required_columns:
                if col not in df.columns:
                    return 0, 0, f"Отсутствует обязательный столбец: {col}"

            imported_count = 0
            skipped_count = 0

            for index, row in df.iterrows():
                try:
                    series = self.normalize_series(row["Серия"])
                    part_number = str(row["Номенклатура"]).strip()

                    if not series or not part_number:
                        skipped_count += 1
                        continue

                    if not re.fullmatch(r"\d{9}", series):
                        print(f"Строка {index}: Серия {series} должна содержать ровно 9 цифр")
                        skipped_count += 1
                        continue

                    if self.check_series_exists(series):
                        print(f"Строка {index}: Серия {series} уже существует")
                        skipped_count += 1
                        continue

                    upp_code = ""
                    if "Код УПП" in df.columns:
                        upp_code = str(row.get("Код УПП", "")).strip()

                    nomenclature = self.get_nomenclature_by_part_number(part_number)
                    if not nomenclature:
                        nomenclature_id = self.add_nomenclature(part_number, upp_code, "")
                        if not nomenclature_id:
                            print(f"Строка {index}: Не удалось создать номенклатуру {part_number}")
                            skipped_count += 1
                            continue
                    else:
                        nomenclature_id = nomenclature[0]

                    expiry_date = None
                    if "Дата годности" in df.columns:
                        expiry_value = row["Дата годности"]
                        if pd.notna(expiry_value):
                            if isinstance(expiry_value, pd.Timestamp):
                                expiry_date = expiry_value.strftime("%Y-%m-%d")
                            elif isinstance(expiry_value, datetime):
                                expiry_date = expiry_value.strftime("%Y-%m-%d")
                            else:
                                try:
                                    expiry_date = datetime.strptime(
                                        str(expiry_value), "%d.%m.%Y"
                                    ).strftime("%Y-%m-%d")
                                except Exception:
                                    try:
                                        expiry_date = datetime.strptime(
                                            str(expiry_value), "%Y-%m-%d"
                                        ).strftime("%Y-%m-%d")
                                    except Exception:
                                        print(f"Не удалось распарсить дату: {expiry_value}")

                    storage_date = datetime.now().strftime("%Y-%m-%d")

                    if self.add_coil(
                        series, nomenclature_id, upp_code, expiry_date, storage_date
                    ):
                        imported_count += 1
                    else:
                        skipped_count += 1

                except Exception as e:
                    print(f"Ошибка в строке {index}: {e}")
                    skipped_count += 1

            return imported_count, skipped_count, "Успешно"

        except Exception as e:
            print(f"Ошибка импорта: {e}")
            return 0, 0, str(e)

    def export_to_excel(self, filepath):
        try:
            reels = self.get_all_reels()

            data = {
                "ID": [],
                "Серия": [],
                "Код УПП": [],
                "Номенклатура": [],
                "Описание": [],
                "Дата годности": [],
                "Дата помещения на хранение": [],
                "Дата изъятия в производство": [],
                "Статус": [],
            }

            for coil in reels:
                data["ID"].append(coil[0])
                data["Серия"].append(coil[1])
                data["Код УПП"].append(coil[2] if coil[2] else "")
                data["Номенклатура"].append(coil[3])
                data["Описание"].append(coil[4] if coil[4] else "")
                data["Дата годности"].append(coil[5] if coil[5] else "")
                data["Дата помещения на хранение"].append(coil[6] if coil[6] else "")
                data["Дата изъятия в производство"].append(coil[7] if coil[7] else "")
                data["Статус"].append(coil[8])

            df = pd.DataFrame(data)

            df.to_excel(filepath, index=False)
            return True, "Экспорт завершен успешно"

        except Exception as e:
            print(f"Ошибка экспорта: {e}")
            return False, str(e)
