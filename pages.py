"""Разделы приложения: заказы, меню, курьеры, отчёты, зоны, пользователи."""
from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit, QDoubleSpinBox,
                             QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget)

import services as s
from widgets import PhoneEdit, BarChart, FormDialog, Table, guarded, money, primary


def card(*widgets):
    frame = QFrame(objectName="card")
    layout = QVBoxLayout(frame)
    for widget in widgets:
        layout.addWidget(widget, int(isinstance(widget, (Table, BarChart))))
    return frame


def row(*widgets):
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    layout.addStretch()
    return box


def button(text, slot):
    result = QPushButton(text)
    result.clicked.connect(slot)
    return result


def combo(records, text, current=None):
    result = QComboBox()
    for record in records:
        result.addItem(text(record), record["id"])
    if current is not None:
        result.setCurrentIndex(result.findData(current))
    return result


def number(value, maximum, decimals=2):
    result = QDoubleSpinBox(maximum=maximum, decimals=decimals)
    result.setValue(value)
    return result


class Page(QWidget):
    def __init__(self, service, title):
        super().__init__()
        self.service = service
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(16, 12, 16, 12)
        self.box.addWidget(QLabel(title, objectName="h1"))

    def refresh(self):
        """Перечитывает данные раздела из базы."""


class OrdersPage(Page):
    HEADERS = ["Номер", "Клиент", "Адрес", "Сумма", "Курьер", "Статус"]

    def __init__(self, service):
        super().__init__(service, "Заказы")
        self.items = {}
        self.client = QLineEdit(placeholderText="Иван Петров")
        self.phone = PhoneEdit()
        self.address = QLineEdit(placeholderText="ул. Ленина, 15")
        self.zone, self.dish, self.courier = QComboBox(), QComboBox(), QComboBox()
        self.zone.currentIndexChanged.connect(self.show_items)
        self.quantity = QSpinBox(minimum=1, maximum=99)
        self.list = QListWidget()
        self.total = QLabel(objectName="h2")
        grid = QGridLayout()
        for i, (text, field) in enumerate((
                ("Клиент", self.client), ("Телефон", self.phone), ("Адрес", self.address),
                ("Зона", self.zone), ("Блюдо", self.dish), ("Кол-во", self.quantity))):
            grid.addWidget(QLabel(text, objectName="muted"), i, 0)
            grid.addWidget(field, i, 1)
        grid.setColumnStretch(1, 1)
        form = QFrame(objectName="card")
        form.setFixedWidth(330)
        left = QVBoxLayout(form)
        left.addWidget(QLabel("Новый заказ", objectName="h2"))
        left.addLayout(grid)
        left.addWidget(row(button("Добавить", self.add_item),
                           button("Убрать", self.remove_item)))
        left.addWidget(self.list)
        left.addWidget(QLabel("Курьер", objectName="muted"))
        left.addWidget(self.courier)
        left.addWidget(self.total)
        left.addWidget(primary("Создать заказ", self.create_order))

        self.search = QLineEdit(placeholderText="Поиск: номер, клиент или адрес")
        self.search.setMinimumWidth(260)
        self.search.textChanged.connect(self.load_orders)
        self.history = QCheckBox("Показать историю")
        self.history.toggled.connect(self.load_orders)
        self.table = Table(self.HEADERS, stretch=(1, 2))
        self.heading = QLabel("Активные заказы", objectName="h2")
        right = card(self.heading,
                     row(self.search, self.history, button("Обновить", self.refresh)), self.table,
                     row(button("Состав", self.details), button("Курьер", self.assign),
                         button("Следующий статус", self.next_status),
                         button("Отменить заказ", self.cancel)))
        body = QHBoxLayout()
        body.addWidget(form)
        body.addWidget(right, 1)
        self.box.addLayout(body)

    def refresh(self):
        for box, records, text in (
                (self.zone, self.service.zones(),
                 lambda z: f"{z['name']} - {money(z['price'])}"),
                (self.dish, self.service.dishes(only_available=True),
                 lambda d: f"{d['name']} - {money(d['price'])}"),
                (self.courier, self.service.couriers(only_free=True),
                 lambda c: c["full_name"])):
            selected = box.currentData()
            box.blockSignals(True)
            box.clear()
            if box is self.courier:
                box.addItem("Назначить позже", None)
            for record in records:
                box.addItem(text(record), record["id"])
            box.setCurrentIndex(max(0, box.findData(selected)))
            box.blockSignals(False)
        self.show_items()
        self.load_orders()

    @guarded
    def load_orders(self):
        self.heading.setText("Все заказы" if self.history.isChecked() else "Активные заказы")
        self.table.fill(
            self.service.orders(self.search.text(), self.history.isChecked()),
            lambda o: (f"#{o['id']}", o["client"], o["address"], money(o["total"]),
                       o["courier"] or "-", o["status"]))

    def show_items(self, *_):
        dishes = {d["id"]: d for d in self.service.dishes()}
        self.list.clear()
        for dish_id, qty in self.items.items():
            dish = dishes[dish_id]
            cost = money(dish["price"] * qty)
            state = "" if dish["is_available"] else " · Стоп-лист"
            self.list.addItem(f"{dish['name']} × {qty}   {cost}{state}")
        zone = next((z for z in self.service.zones()
                     if z["id"] == self.zone.currentData()), None)
        total = self.service.calc_total(
            [(dishes[i]["price"], q) for i, q in self.items.items()],
            zone["price"] if zone and self.items else 0)
        self.total.setText(f"Итого: {money(total)}")

    @guarded
    def add_item(self):
        dish_id = self.dish.currentData()
        if dish_id is None:
            raise s.ValidationError("В меню нет доступных блюд.")
        self.items[dish_id] = self.items.get(dish_id, 0) + self.quantity.value()
        self.quantity.setValue(1)
        self.show_items()

    @guarded
    def remove_item(self):
        if self.list.currentRow() >= 0:
            self.items.pop(list(self.items)[self.list.currentRow()])
            self.show_items()

    @guarded
    def create_order(self):
        created = self.service.create_order(self.client.text(), self.phone.text(), self.address.text(),
                                  self.zone.currentData(), self.items,
                                  self.courier.currentData())
        self.items = {}
        for field in (self.client, self.phone, self.address):
            field.clear()
        self.search.clear()
        self.history.setChecked(False)
        self.courier.setCurrentIndex(0)
        self.refresh()
        for index, order in enumerate(self.table.records):
            if order["id"] == created:
                self.table.selectRow(index)
                break

    @guarded
    def details(self):
        show_details(self, self.table.current())

    @guarded
    def assign(self):
        order, free = self.table.current(), self.service.couriers(only_free=True)
        if not free:
            raise s.ValidationError("Свободных курьеров сейчас нет.")
        box = combo(free, lambda c: f"{c['full_name']} ({c['transport'].lower()})")
        if FormDialog(self, f"Курьер для заказа #{order['id']}", [("Курьер", box)],
                      lambda: self.service.assign_courier(order["id"],
                                                          box.currentData())).exec():
            self.refresh()

    @guarded
    def next_status(self):
        order = self.table.current()
        following = s.TRANSITIONS[order["status_id"]]
        if not following:
            raise s.ValidationError("Заказ уже завершён.")
        self.service.set_order_status(order["id"], following[0])
        self.refresh()

    @guarded
    def cancel(self):
        order = self.table.current()
        if QMessageBox.question(self, "Отмена заказа", f"Отменить заказ #{order['id']}?"
                                ) == QMessageBox.StandardButton.Yes:
            self.service.set_order_status(order["id"], s.CANCELLED)
            self.refresh()


def show_details(page, order):
    lines = [f"{i['name']} × {i['quantity']} = {money(i['price'] * i['quantity'])}"
             for i in page.service.order_items(order["id"])]
    QMessageBox.information(
        page, f"Заказ #{order['id']}",
        f"{order['client']}, {order['phone']}\n{order['address']} ({order['zone']})\n"
        f"Создан: {order['created_at']}\n\n" + "\n".join(lines) +
        f"\nДоставка: {money(order['delivery_price'])}\nИтого: {money(order['total'])}")


class MenuPage(Page):
    def __init__(self, service):
        super().__init__(service, "Меню")
        self.category = None
        group = QButtonGroup(self)
        buttons = []
        for record in [{"id": None, "name": "Все"}] + service.categories():
            item = QPushButton(record["name"], checkable=True, checked=record["id"] is None)
            item.clicked.connect(lambda _, c=record["id"]: self.choose(c))
            group.addButton(item)
            buttons.append(item)
        self.table = Table(["Блюдо", "Описание", "Категория", "Вес, г", "Цена", "Доступность"],
                           stretch=(0, 1))
        self.box.addWidget(card(row(*buttons), self.table,
                                row(primary("Добавить", lambda: self.edit(None)),
                                    button("Изменить", self.change),
                                    button("В стоп-лист / вернуть", self.toggle))))

    def choose(self, category_id):
        self.category = category_id
        self.refresh()

    def refresh(self):
        self.table.fill(self.service.dishes(self.category), lambda d: (
            d["name"], d["description"], d["category"], d["weight"], money(d["price"]),
            "В наличии" if d["is_available"] else "Стоп-лист"))

    @guarded
    def change(self):
        self.edit(self.table.current())

    @guarded
    def toggle(self):
        d = self.table.current()
        self.service.save_dish(d["id"], d["category_id"], d["name"], d["description"],
                               d["price"], d["weight"], not d["is_available"])
        self.refresh()

    def edit(self, dish):
        d = dish or {"id": None, "category_id": self.category or 1, "name": "",
                     "description": "", "price": 0, "weight": 0, "is_available": 1}
        category = combo(self.service.categories(), lambda c: c["name"], d["category_id"])
        name, about = QLineEdit(d["name"]), QLineEdit(d["description"])
        price, weight = number(d["price"], 100000), number(d["weight"], 10000, 0)
        available = QCheckBox("Доступно для заказа", checked=bool(d["is_available"]))
        if FormDialog(self, "Блюдо", [
                ("Категория", category), ("Название", name), ("Описание", about),
                ("Цена, ₽", price), ("Вес, г", weight), ("", available)],
                lambda: self.service.save_dish(
                    d["id"], category.currentData(), name.text(), about.text(), price.value(),
                    int(weight.value()), available.isChecked())).exec():
            self.refresh()


class CouriersPage(Page):
    def __init__(self, service):
        super().__init__(service, "Курьеры")
        self.table = Table(["ФИО", "Телефон", "Транспорт", "Статус", "Заказ", "Рейтинг"],
                           stretch=(0, 1))
        actions = [button("Свободен / Офлайн", self.toggle)]
        if service.user["role_id"] == s.ADMIN:
            actions = [primary("Добавить курьера", lambda: self.edit(None)),
                       button("Изменить", self.change)] + actions
        self.box.addWidget(card(self.table, row(*actions)))

    def refresh(self):
        self.table.fill(self.service.couriers(), lambda c: (
            c["full_name"], c["phone"], c["transport"], c["status"],
            f"#{c['order_id']}" if c["order_id"] else "-", f"{c['rating']:.1f}"))

    @guarded
    def change(self):
        self.edit(self.table.current())

    @guarded
    def toggle(self):
        courier = self.table.current()
        self.service.set_courier_status(
            courier["id"], s.OFFLINE if courier["status_id"] == s.FREE else s.FREE)
        self.refresh()

    def edit(self, courier):
        c = courier or {"full_name": "", "phone": "", "login": "", "rating": 5,
                        "transport": "Пешком"}
        name, phone = QLineEdit(c["full_name"]), PhoneEdit(c["phone"])
        login = QLineEdit(c["login"])
        password = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        transport = QComboBox()
        transport.addItems(["Пешком", "Велосипед", "Автомобиль"])
        transport.setCurrentText(c["transport"])
        rating = number(c["rating"], 5, 1)
        if FormDialog(self, "Курьер", [
                ("ФИО", name), ("Телефон", phone), ("Транспорт", transport),
                ("Рейтинг", rating), ("Логин", login), ("Пароль", password)],
                lambda: self.service.save_courier(
                    courier, login.text(), password.text(), name.text(), phone.text(),
                    transport.currentText(), rating.value())).exec():
            self.refresh()


class ReportsPage(Page):
    def __init__(self, service):
        super().__init__(service, "Отчёты")
        today = QDate.currentDate()
        self.start = QDateEdit(today.addDays(-6), calendarPopup=True)
        self.end = QDateEdit(today, calendarPopup=True)
        for field in (self.start, self.end):
            field.setDisplayFormat("dd.MM.yyyy")
        self.box.addWidget(card(row(QLabel("Дата с"), self.start, QLabel("Дата по"), self.end,
                                    primary("Сформировать", self.build))))
        self.values, cards = {}, QHBoxLayout()
        for key, title in (("orders", "Заказов"), ("revenue", "Выручка"),
                           ("average", "Средний чек"), ("delivered", "Доставлено")):
            self.values[key] = QLabel("-", objectName="value")
            cards.addWidget(card(QLabel(title, objectName="muted"), self.values[key]))
        self.box.addLayout(cards)
        self.daily = Table(["Дата", "Заказов", "Доставлено", "Выручка", "Средний чек"],
                           stretch=(0, 1, 2, 3, 4))
        self.daily.setMinimumHeight(120)
        self.box.addWidget(card(self.daily), 1)
        self.chart = BarChart()
        self.box.addWidget(card(QLabel("Статистика заказов по дням", objectName="h2"),
                                self.chart), 1)

    def refresh(self):
        self.build()

    @guarded
    def build(self):
        report = self.service.report(self.start.date().toString(Qt.DateFormat.ISODate),
                                     self.end.date().toString(Qt.DateFormat.ISODate))
        for key, label in self.values.items():
            label.setText(money(report[key]) if key in ("revenue", "average")
                          else str(report[key]))
        self.daily.fill(report["days"], lambda d: (
            ".".join(reversed(d["day"].split("-"))), d["orders"], d["delivered"],
            money(d["revenue"]), money(d["revenue"] / d["delivered"] if d["delivered"] else 0)))
        self.chart.set_data([(f"{d['day'][8:]}.{d['day'][5:7]}", d["orders"])
                             for d in report["days"]])


class ZonesPage(Page):
    def __init__(self, service):
        super().__init__(service, "Зоны доставки")
        self.table = Table(["Зона", "Стоимость доставки"], stretch=(0, 1))
        self.box.addWidget(card(self.table, row(
            primary("Добавить", lambda: self.edit({"id": None, "name": "", "price": 0})),
            button("Изменить", self.change))))

    def refresh(self):
        self.table.fill(self.service.zones(), lambda z: (z["name"], money(z["price"])))

    @guarded
    def change(self):
        self.edit(self.table.current())

    def edit(self, zone):
        name, price = QLineEdit(zone["name"]), number(zone["price"], 100000)
        if FormDialog(self, "Зона доставки", [("Название", name), ("Стоимость, ₽", price)],
                      lambda: self.service.save_zone(zone["id"], name.text(),
                                                     price.value())).exec():
            self.refresh()


class UsersPage(Page):
    def __init__(self, service):
        super().__init__(service, "Пользователи")
        self.table = Table(["Логин", "ФИО", "Роль", "Состояние"], stretch=(0, 1))
        self.box.addWidget(card(self.table, row(
            primary("Добавить", lambda: self.edit({"id": None, "login": "", "full_name": "",
                                                   "role_id": s.OPERATOR, "is_active": 1})),
            button("Изменить", self.change))))

    def refresh(self):
        self.table.fill(self.service.users(), lambda u: (
            u["login"], u["full_name"], u["role"],
            "Активен" if u["is_active"] else "Отключён"))

    @guarded
    def change(self):
        self.edit(self.table.current())

    def edit(self, user):
        login, name = QLineEdit(user["login"]), QLineEdit(user["full_name"])
        password = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        role = combo([{"id": s.OPERATOR, "name": "Оператор"},
                      {"id": s.ADMIN, "name": "Администратор"}],
                     lambda r: r["name"], user["role_id"])
        active = QCheckBox("Учётная запись активна", checked=bool(user["is_active"]))
        if FormDialog(self, "Пользователь", [("Логин", login), ("Пароль", password),
                                             ("ФИО", name), ("Роль", role), ("", active)],
                      lambda: self.service.save_user(
                          user["id"], login.text(), password.text(), name.text(),
                          role.currentData(), int(active.isChecked()))).exec():
            self.refresh()


class MyOrdersPage(Page):
    def __init__(self, service):
        super().__init__(service, "Мои заказы")
        self.table = Table(["Номер", "Клиент", "Телефон", "Адрес", "Сумма", "Статус"],
                           stretch=(1, 3))
        self.history = QCheckBox("Показать историю")
        self.history.toggled.connect(self.refresh)
        self.depart = primary("В пути", self.start)
        self.deliver = primary("Доставлен", self.finish)
        self.table.currentCellChanged.connect(self.update_actions)
        self.box.addWidget(card(row(self.history, button("Обновить", self.refresh)),
                                self.table, row(button("Состав", self.details),
                                                self.depart, self.deliver)))

    def update_actions(self, *_):
        i = self.table.currentRow()
        status = self.table.records[i]["status_id"] if 0 <= i < len(self.table.records) else None
        self.depart.setEnabled(status == s.COOKING)
        self.deliver.setEnabled(status == s.ON_WAY)

    def refresh(self, *_):
        self.table.fill(
            self.service.orders("", self.history.isChecked(), self.service.my_courier_id()),
            lambda o: (f"#{o['id']}", o["client"], o["phone"], o["address"],
                       money(o["total"]), o["status"]))
        if self.table.rowCount() == 1:
            self.table.selectRow(0)
        self.update_actions()

    @guarded
    def details(self):
        show_details(self, self.table.current())

    @guarded
    def start(self):
        self.service.set_order_status(self.table.current()["id"], s.ON_WAY)
        self.refresh()

    @guarded
    def finish(self):
        self.service.set_order_status(self.table.current()["id"], s.DELIVERED)
        self.refresh()
