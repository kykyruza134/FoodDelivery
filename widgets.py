"""Общие элементы интерфейса: стиль, таблица, диалог с формой, график."""
import re
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QKeySequence
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QLineEdit, QDialog, QDialogButtonBox, QFormLayout,
                             QHeaderView, QMessageBox, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

import psycopg
from database import BASE_DIR
from services import ValidationError

GREEN = "#15923f"
ARROW = (BASE_DIR / "arrow.svg").as_posix()
STYLE = f"""
* {{ font-family: 'Segoe UI', Arial; font-size: 13px; color: #1f2933; }}
QMainWindow, QDialog {{ background: #f6f7f8; }}
QFrame#card {{ background: white; border: 1px solid #dde1e5; border-radius: 8px; }}
QLabel#h1 {{ font-size: 19px; font-weight: 600; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#value {{ font-size: 21px; font-weight: 700; }}
QLabel#muted {{ color: #6b7680; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QListWidget {{
    background: white; border: 1px solid #cfd5da; border-radius: 5px; padding: 5px; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url({ARROW}); width: 12px; }}
QPushButton {{ background: white; border: 1px solid #cfd5da; border-radius: 5px;
    padding: 7px 14px; }}
QPushButton:hover {{ background: #eef6f0; }}
QPushButton:checked {{ background: #e3f4e8; color: {GREEN}; font-weight: 600; }}
QPushButton#primary {{ background: {GREEN}; color: white; border: none; font-weight: 600; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 10px 24px; background: white; }}
QTabBar::tab:selected {{ background: #e3f4e8; color: {GREEN}; font-weight: 600; }}
QPushButton:disabled, QPushButton#primary:disabled {{ color: #78838b; background: #edf0f2; }}
QPushButton#primary:hover {{ background: #107a35; }}
QTableWidget {{ selection-background-color: #d9f3e4; selection-color: #153325; background: white; border: none; gridline-color: #e8ebee; }}
QHeaderView::section {{ background: #f1f3f5; border: none; padding: 7px; font-weight: 600; }}
"""
STATUS_COLORS = {"Новый": "#dbeafe", "Готовится": "#fef3c7", "В пути": "#e0e7ff",
                 "Доставлен": "#d1fae5", "Отменён": "#fee2e2", "Свободен": "#d1fae5",
                 "На заказе": "#fef3c7", "Офлайн": "#e5e7eb", "В наличии": "#d1fae5",
                 "Стоп-лист": "#fee2e2"}


def money(value):
    return f"{value:,.2f} ₽".replace(",", " ").replace(".", ",")


def primary(text, slot):
    button = QPushButton(text, objectName="primary")
    button.clicked.connect(slot)
    return button


def guarded(method):
    """Показывает ошибки проверки данных в окне сообщения."""
    def wrapper(self, *_):
        try:
            return method(self)
        except psycopg.Error:
            QMessageBox.warning(self, "База данных", "Не удалось выполнить операцию. Проверьте подключение и обновите данные.")
        except ValidationError as error:
            QMessageBox.warning(self, "Проверьте данные", str(error))
    return wrapper


class PhoneEdit(QLineEdit):
    """Десять цифр после фиксированного кода страны."""

    def __init__(self, value=""):
        super().__init__()
        self.setInputMask("+7 (999) 999-99-99;_")
        self.setToolTip("Введите 10 цифр или вставьте номер с +7 или 8")
        self.setText(value)

    @staticmethod
    def digits(value):
        if not re.fullmatch(r"[\d\s()+_-]*", value, re.ASCII):
            return None
        number = re.sub(r"\D", "", value)
        if len(number) == 11 and number[0] in "78":
            number = number[1:]
        return number if len(number) <= 10 else None

    def setText(self, value):
        number = self.digits(value)
        super().setText("+7" + (number or ""))
        self.setCursorPosition(4 if not number else len(self.displayText()))

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if self.displayText() == "+7 (___) ___-__-__":
            self.setCursorPosition(4)

    def paste(self):
        number = self.digits(QApplication.clipboard().text())
        if not number:
            return
        if len(number) == 10:
            self.setSelection(4, len(self.displayText()) - 4)
        self.insert(number)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste()
        else:
            if event.text().isdigit() and self.selectionStart() == 0:
                self.setSelection(4, max(0, self.selectionEnd() - 4))
            elif event.text().isdigit() and self.cursorPosition() < 4:
                self.setCursorPosition(4)
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        for action in menu.actions():
            if action.objectName() == "edit-paste":
                action.triggered.disconnect()
                action.triggered.connect(self.paste)
        menu.exec(event.globalPos())
        menu.deleteLater()


class Table(QTableWidget):
    """Таблица только для чтения; в строке хранится исходная запись."""

    def __init__(self, headers, stretch):
        super().__init__(0, len(headers))
        self.records = []
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(36)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for column in stretch:
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)

    def fill(self, records, to_cells):
        previous = self.records[self.currentRow()].get("id") if 0 <= self.currentRow() < len(self.records) else None
        self.setCurrentCell(-1, -1)
        self.records = records
        self.setRowCount(len(records))
        for r, record in enumerate(records):
            for c, value in enumerate(to_cells(record)):
                item = QTableWidgetItem(str(value))
                if value in STATUS_COLORS:
                    item.setBackground(QColor(STATUS_COLORS[value]))
                item.setToolTip(str(value))
                self.setItem(r, c, item)
            if previous is not None and record.get("id") == previous:
                self.selectRow(r)

    def current(self):
        if not 0 <= self.currentRow() < len(self.records):
            raise ValidationError("Выберите строку в таблице.")
        return self.records[self.currentRow()]


class FormDialog(QDialog):
    """Окно ввода: поля [(подпись, виджет)] и функция сохранения."""

    def __init__(self, parent, title, fields, save):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.save = save
        form = QFormLayout()
        for label, widget in fields:
            form.addRow(label, widget)
        buttons = QDialogButtonBox()
        buttons.addButton(primary("Сохранить", self.submit),
                          QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    @guarded
    def submit(self):
        self.save()
        self.accept()


class BarChart(QWidget):
    """Столбчатая диаграмма количества заказов по дням."""

    def __init__(self):
        super().__init__()
        self.data = []
        self.setMinimumHeight(150)

    def set_data(self, data):
        self.data = data
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = Qt.AlignmentFlag.AlignCenter
        if not self.data:
            painter.drawText(self.rect(), center, "За выбранный период заказов нет")
            return
        step = self.width() / len(self.data)
        top = max(value for _, value in self.data)
        stride = max(1, int(53 / step) + 1)
        for i, (label, value) in enumerate(self.data):
            height = (self.height() - 50) * value / top
            bar = QRectF(i * step + (step - min(step * .6, 90)) / 2, self.height() - 25 - height,
                         min(step * .6, 90), height)
            painter.fillRect(bar, QColor(GREEN))
            if i % stride == 0:
                x = max(0, min(self.width() - 52, (i + .5) * step - 26))
                painter.drawText(QRectF(x, bar.top() - 20, 52, 18), center, str(value))
                painter.drawText(QRectF(x, self.height() - 22, 52, 20), center, label)
