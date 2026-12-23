"""Точка входа: окно авторизации и главное окно с разделами по ролям."""
import configparser
import sys

import psycopg
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QDialog, QLabel, QLineEdit, QMainWindow,
                             QMessageBox, QPushButton, QTabWidget, QVBoxLayout)

import pages
import services as s
from database import connect, init_db
from widgets import STYLE, guarded, primary


class LoginDialog(QDialog):
    def __init__(self, service):
        super().__init__()
        self.service = service
        self.setWindowTitle("FoodDelivery - вход")
        self.setFixedWidth(388)
        self.login = QLineEdit(placeholderText="Логин")
        self.password = QLineEdit(placeholderText="Пароль",
                                  echoMode=QLineEdit.EchoMode.Password)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        center = Qt.AlignmentFlag.AlignCenter
        layout.addWidget(QLabel("FoodDelivery", objectName="h1"), alignment=center)
        layout.addWidget(QLabel("Информационная система службы доставки еды",
                                objectName="muted"), alignment=center)
        submit = primary("Войти", self.enter)
        submit.setDefault(True)
        for widget in (self.login, self.password, submit):
            layout.addWidget(widget)

    @guarded
    def enter(self):
        self.service.login(self.login.text(), self.password.text())
        self.accept()


class MainWindow(QMainWindow):
    """Набор вкладок зависит от роли пользователя."""
    SECTIONS = {
        s.ADMIN: (("Заказы", pages.OrdersPage), ("Меню", pages.MenuPage),
                  ("Курьеры", pages.CouriersPage), ("Отчёты", pages.ReportsPage),
                  ("Зоны", pages.ZonesPage), ("Пользователи", pages.UsersPage)),
        s.OPERATOR: (("Заказы", pages.OrdersPage), ("Курьеры", pages.CouriersPage)),
        s.COURIER: (("Мои заказы", pages.MyOrdersPage),),
    }

    def __init__(self, service):
        super().__init__()
        self.relogin = False
        self.setWindowTitle("FoodDelivery - служба доставки еды")
        self.setMinimumSize(1024, 680)
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1190, available.width()), min(735, available.height() - 42))
        self.tabs = QTabWidget()
        for title, page in self.SECTIONS[service.user["role_id"]]:
            self.tabs.addTab(page(service), title)
        self.tabs.currentChanged.connect(lambda _: self.tabs.currentWidget().refresh())
        brand = QLabel("  FoodDelivery  ", objectName="h1")
        self.tabs.setCornerWidget(brand, Qt.Corner.TopLeftCorner)
        leave = QPushButton(f"{service.user['role']}: выйти")
        leave.clicked.connect(self.logout)
        self.tabs.setCornerWidget(leave)
        self.setCentralWidget(self.tabs)
        self.tabs.currentWidget().refresh()

    def logout(self):
        self.relogin = True
        self.close()


def main(conn=None):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    app.setQuitOnLastWindowClosed(False)
    try:
        if conn is None:
            conn = connect()
        init_db(conn)
    except (psycopg.Error, configparser.Error, OSError, ValueError) as error:
        QMessageBox.critical(None, "База данных недоступна",
                             f"Проверьте параметры в config.ini.\n\n{error}")
        return 1
    app.setQuitOnLastWindowClosed(True)
    while True:
        service = s.Service(conn)
        if not LoginDialog(service).exec():
            return 0
        window = MainWindow(service)
        window.show()
        app.exec()
        if not window.relogin:
            return 0


if __name__ == "__main__":
    sys.exit(main())
