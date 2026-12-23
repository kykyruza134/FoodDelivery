"""Бизнес-логика: проверка данных, расчёт стоимости, статусы, отчёты."""
import re
from datetime import datetime

from psycopg import errors

from database import check_password, hash_password

ADMIN, OPERATOR, COURIER = 1, 2, 3
FREE, BUSY, OFFLINE = 1, 2, 3
NEW, COOKING, ON_WAY, DELIVERED, CANCELLED = range(1, 6)

# Допустимые переходы между статусами заказа
TRANSITIONS = {NEW: (COOKING, CANCELLED), COOKING: (ON_WAY, CANCELLED),
               ON_WAY: (DELIVERED, CANCELLED), DELIVERED: (), CANCELLED: ()}


class ValidationError(Exception):
    """Ошибка ввода, текст которой показывается пользователю."""


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def require(value, field):
    value = (value or "").strip()
    if not value:
        raise ValidationError(f"Заполните поле «{field}».")
    return value


def check_phone(value):
    digits = re.sub(r"\D", "", require(value, "Телефон"))
    if len(digits) != 11 or digits[0] not in "78":
        raise ValidationError("Телефон должен содержать 11 цифр, например +7 900 111-22-33.")
    return f"+7 {digits[1:4]} {digits[4:7]}-{digits[7:9]}-{digits[9:]}"


class Service:
    def __init__(self, conn):
        self.conn = conn
        self.user = None

    def rows(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def allow(self, *roles):
        if self.user is None or self.user["role_id"] not in roles:
            raise ValidationError("Недостаточно прав для выполнения операции.")

    def write(self, sql, params):
        """Выполняет запрос и переводит ошибку уникальности в понятное сообщение."""
        try:
            return self.conn.execute(sql, params)
        except errors.UniqueViolation:
            raise ValidationError("Такая запись уже существует.") from None

    # Пользователи
    def login(self, login, password):
        self.user = None
        row = self.conn.execute(
            "SELECT u.*, r.name AS role FROM users u JOIN roles r ON r.id = u.role_id "
            "WHERE u.login = %s AND u.is_active = 1", (login.strip(),)).fetchone()
        if row is None or not check_password(password, row["password_hash"]):
            raise ValidationError("Неверный логин или пароль.")
        self.user = row
        return row

    def users(self):
        self.allow(ADMIN)
        return self.rows("SELECT u.id, u.login, u.full_name, u.role_id, r.name AS role, "
                         "u.is_active FROM users u JOIN roles r ON r.id = u.role_id "
                         "WHERE u.role_id <> 3 ORDER BY u.id")

    def save_user(self, user_id, login, password, full_name, role_id, is_active=1):
        self.allow(ADMIN)
        login, full_name = require(login, "Логин"), require(full_name, "ФИО")
        if (password or not user_id) and len(password) < 6:
            raise ValidationError("Пароль должен содержать не менее 6 символов.")
        if user_id == self.user["id"] and (role_id != ADMIN or not is_active):
            raise ValidationError("Нельзя отключить собственную учётную запись.")
        if not user_id:
            return self.write(
                "INSERT INTO users (login, password_hash, full_name, role_id, is_active) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (login, hash_password(password), full_name, role_id, is_active)
            ).fetchone()["id"]
        self.write("UPDATE users SET login = %s, full_name = %s, role_id = %s, "
                   "is_active = %s WHERE id = %s",
                   (login, full_name, role_id, is_active, user_id))
        if password:
            self.write("UPDATE users SET password_hash = %s WHERE id = %s",
                       (hash_password(password), user_id))
        return user_id

    # Меню и зоны доставки
    def categories(self):
        self.allow(ADMIN, OPERATOR)
        return self.rows("SELECT * FROM categories ORDER BY id")

    def dishes(self, category_id=None, only_available=False):
        self.allow(ADMIN, OPERATOR)
        return self.rows(
            "SELECT d.*, c.name AS category FROM dishes d JOIN categories c "
            "ON c.id = d.category_id WHERE (%s::int IS NULL OR d.category_id = %s) "
            "AND (NOT %s OR d.is_available = 1) ORDER BY c.id, d.name",
            (category_id, category_id, only_available))

    def save_dish(self, dish_id, category_id, name, description, price, weight, available):
        self.allow(ADMIN)
        name, price = require(name, "Название"), round(price, 2)
        if price <= 0 or weight <= 0:
            raise ValidationError("Цена и вес порции должны быть больше нуля.")
        data = (category_id, name, description.strip(), price, weight, int(available))
        if dish_id:
            self.write("UPDATE dishes SET category_id = %s, name = %s, description = %s, "
                       "price = %s, weight = %s, is_available = %s WHERE id = %s",
                       data + (dish_id,))
        else:
            self.write("INSERT INTO dishes (category_id, name, description, price, weight, "
                       "is_available) VALUES (%s, %s, %s, %s, %s, %s)", data)

    def zones(self):
        self.allow(ADMIN, OPERATOR)
        return self.rows("SELECT * FROM zones ORDER BY price, name")

    def save_zone(self, zone_id, name, price):
        self.allow(ADMIN)
        name = require(name, "Название зоны")
        if price < 0:
            raise ValidationError("Стоимость доставки не может быть отрицательной.")
        if zone_id:
            self.write("UPDATE zones SET name = %s, price = %s WHERE id = %s",
                       (name, round(price, 2), zone_id))
        else:
            self.write("INSERT INTO zones (name, price) VALUES (%s, %s)",
                       (name, round(price, 2)))

    # Курьеры
    def couriers(self, only_free=False):
        self.allow(ADMIN, OPERATOR)
        return self.rows(
            "SELECT c.*, u.full_name, u.login, s.name AS status, o.id AS order_id "
            "FROM couriers c JOIN users u ON u.id = c.user_id "
            "JOIN courier_statuses s ON s.id = c.status_id "
            "LEFT JOIN orders o ON o.courier_id = c.id AND o.status_id IN (1, 2, 3) "
            "WHERE NOT %s OR c.status_id = 1 ORDER BY u.full_name", (only_free,))

    def save_courier(self, courier, login, password, full_name, phone, transport, rating):
        self.allow(ADMIN)
        phone = check_phone(phone)
        with self.conn.transaction():
            user_id = self.save_user(courier["user_id"] if courier else None,
                                     login, password, full_name, COURIER)
            if courier:
                self.write("UPDATE couriers SET phone = %s, transport = %s, rating = %s "
                           "WHERE id = %s", (phone, transport, rating, courier["id"]))
            else:
                self.write("INSERT INTO couriers (user_id, phone, transport, rating) "
                           "VALUES (%s, %s, %s, %s)", (user_id, phone, transport, rating))

    def set_courier_status(self, courier_id, status_id):
        self.allow(ADMIN, OPERATOR)
        if status_id not in (FREE, OFFLINE):
            raise ValidationError("Статус «На заказе» устанавливается при назначении заказа.")
        done = self.conn.execute(
            "UPDATE couriers SET status_id = %s WHERE id = %s AND status_id <> %s",
            (status_id, courier_id, BUSY)).rowcount
        if not done:
            raise ValidationError("Статус курьера, выполняющего заказ, изменить нельзя.")

    # Заказы
    @staticmethod
    def calc_total(items, delivery_price):
        """Стоимость = сумма (цена * количество) + стоимость доставки."""
        return round(sum(price * qty for price, qty in items) + delivery_price, 2)

    def create_order(self, client, phone, address, zone_id, items, courier_id=None):
        """items - словарь {id блюда: количество}."""
        self.allow(ADMIN, OPERATOR)
        client, address = require(client, "Клиент"), require(address, "Адрес")
        phone = check_phone(phone)
        if not items or any(type(qty) is not int or qty <= 0 for qty in items.values()):
            raise ValidationError("Добавьте в заказ хотя бы одно блюдо.")
        with self.conn.transaction():
            dishes = self.rows("SELECT id, price FROM dishes "
                               "WHERE id = ANY(%s) AND is_available = 1 FOR SHARE", (list(items),))
            if len(dishes) != len(items):
                raise ValidationError("Одно из блюд находится в стоп-листе.")
            zone = self.conn.execute("SELECT price FROM zones WHERE id = %s FOR SHARE",
                                     (zone_id,)).fetchone()
            if zone is None:
                raise ValidationError("Выберите зону доставки.")
            total = self.calc_total([(d["price"], items[d["id"]]) for d in dishes],
                                    zone["price"])
            client_id = self.conn.execute(
                "INSERT INTO clients (full_name, phone) VALUES (%s, %s) ON CONFLICT (phone) "
                "DO UPDATE SET full_name = EXCLUDED.full_name RETURNING id",
                (client, phone)).fetchone()["id"]
            order_id = self.conn.execute(
                "INSERT INTO orders (client_id, address, zone_id, delivery_price, total, "
                "created_at) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (client_id, address, zone_id, zone["price"], total, now())).fetchone()["id"]
            for d in dishes:
                self.conn.execute("INSERT INTO order_items VALUES (%s, %s, %s, %s)",
                                  (order_id, d["id"], items[d["id"]], d["price"]))
            if courier_id:
                self.assign_courier(order_id, courier_id)
        return order_id

    def orders(self, search="", history=False, courier_id=None):
        self.allow(ADMIN, OPERATOR, COURIER)
        if self.user["role_id"] == COURIER:
            own = self.my_courier_id()
            if courier_id is not None and courier_id != own:
                raise ValidationError("Можно просматривать только свои заказы.")
            courier_id = own
        pattern = f"%{search.strip()}%"
        return self.rows(
            "SELECT o.*, cl.full_name AS client, cl.phone, z.name AS zone, s.name AS status, "
            "u.full_name AS courier FROM orders o JOIN clients cl ON cl.id = o.client_id "
            "JOIN zones z ON z.id = o.zone_id JOIN order_statuses s ON s.id = o.status_id "
            "LEFT JOIN couriers c ON c.id = o.courier_id LEFT JOIN users u ON u.id = c.user_id "
            "WHERE (%s OR o.status_id IN (1, 2, 3)) "
            "AND (%s::int IS NULL OR o.courier_id = %s) "
            "AND (cl.full_name ILIKE %s OR o.address ILIKE %s OR o.id::text LIKE %s) "
            "ORDER BY o.id DESC",
            (history, courier_id, courier_id, pattern, pattern, pattern))

    def order_items(self, order_id):
        self.allow(ADMIN, OPERATOR, COURIER)
        own = self.my_courier_id() if self.user["role_id"] == COURIER else None
        items = self.rows("SELECT d.name, i.quantity, i.price FROM order_items i "
                          "JOIN orders o ON o.id = i.order_id "
                          "JOIN dishes d ON d.id = i.dish_id WHERE i.order_id = %s "
                          "AND (%s::int IS NULL OR o.courier_id = %s) ORDER BY d.name",
                          (order_id, own, own))
        if not items:
            raise ValidationError("Заказ недоступен. Обновите список.")
        return items

    def assign_courier(self, order_id, courier_id):
        self.allow(ADMIN, OPERATOR)
        with self.conn.transaction():
            order = self.conn.execute("SELECT * FROM orders WHERE id = %s FOR UPDATE",
                                      (order_id,)).fetchone()
            if order is None:
                raise ValidationError("Заказ не найден.")
            if order["status_id"] not in (NEW, COOKING):
                raise ValidationError("Курьера можно назначить только на новый "
                                      "или готовящийся заказ.")
            busy = self.conn.execute(
                "UPDATE couriers SET status_id = %s WHERE id = %s AND status_id = %s",
                (BUSY, courier_id, FREE)).rowcount
            if not busy:
                raise ValidationError("Курьер уже занят или не на смене.")
            if order["courier_id"]:
                self.conn.execute("UPDATE couriers SET status_id = %s WHERE id = %s",
                                  (FREE, order["courier_id"]))
            self.conn.execute("UPDATE orders SET courier_id = %s WHERE id = %s",
                              (courier_id, order_id))

    def set_order_status(self, order_id, status_id):
        self.allow(ADMIN, OPERATOR, COURIER)
        with self.conn.transaction():
            order = self.conn.execute("SELECT * FROM orders WHERE id = %s FOR UPDATE",
                                      (order_id,)).fetchone()
            if order is None:
                raise ValidationError("Заказ не найден.")
            if self.user["role_id"] == COURIER and (
                    order["courier_id"] != self.my_courier_id()
                    or status_id not in (ON_WAY, DELIVERED)):
                raise ValidationError("Недостаточно прав для выполнения операции.")
            if status_id not in TRANSITIONS[order["status_id"]]:
                raise ValidationError("Недопустимое изменение статуса заказа.")
            if status_id == ON_WAY and not order["courier_id"]:
                raise ValidationError("Сначала назначьте на заказ курьера.")
            finished = now() if status_id in (DELIVERED, CANCELLED) else None
            self.conn.execute("UPDATE orders SET status_id = %s, finished_at = %s "
                              "WHERE id = %s", (status_id, finished, order_id))
            if finished and order["courier_id"]:
                self.conn.execute("UPDATE couriers SET status_id = %s WHERE id = %s",
                                  (FREE, order["courier_id"]))

    def my_courier_id(self):
        self.allow(COURIER)
        row = self.conn.execute("SELECT id FROM couriers WHERE user_id = %s",
                                (self.user["id"],)).fetchone()
        if not row:
            raise ValidationError("Для этой учётной записи не задан курьер.")
        return row["id"]

    # Отчёты
    def report(self, date_from, date_to):
        """Показатели за период; даты - строки YYYY-MM-DD включительно."""
        self.allow(ADMIN)
        if date_from > date_to:
            raise ValidationError("Дата начала периода позже даты окончания.")
        days = self.rows(
            "SELECT left(created_at, 10) AS day, count(*) AS orders, "
            "count(*) FILTER (WHERE status_id = 4) AS delivered, "
            "coalesce(sum(round(total::numeric, 2)) FILTER (WHERE status_id = 4), 0) AS revenue "
            "FROM orders WHERE left(created_at, 10) BETWEEN %s AND %s "
            "GROUP BY day ORDER BY day", (date_from, date_to))
        revenue = round(sum(float(d["revenue"]) for d in days), 2)
        delivered = sum(d["delivered"] for d in days)
        return {"orders": sum(d["orders"] for d in days), "delivered": delivered,
                "revenue": revenue, "days": days,
                "average": round(revenue / delivered, 2) if delivered else 0.0}