-- Структура базы данных информационной системы службы доставки еды
CREATE TABLE IF NOT EXISTS roles (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    role_id       INTEGER NOT NULL REFERENCES roles(id),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);
CREATE TABLE IF NOT EXISTS courier_statuses (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS couriers (
    id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id   INTEGER NOT NULL UNIQUE REFERENCES users(id),
    phone     TEXT NOT NULL UNIQUE,
    transport TEXT NOT NULL CHECK (transport IN ('Пешком', 'Велосипед', 'Автомобиль')),
    status_id INTEGER NOT NULL DEFAULT 1 REFERENCES courier_statuses(id),
    rating    REAL NOT NULL DEFAULT 5 CHECK (rating BETWEEN 0 AND 5)
);
CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dishes (
    id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id  INTEGER NOT NULL REFERENCES categories(id),
    name         TEXT NOT NULL UNIQUE,
    description  TEXT NOT NULL DEFAULT '',
    price        REAL NOT NULL CHECK (price > 0),
    weight       INTEGER NOT NULL CHECK (weight > 0),
    is_available INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1))
);
CREATE TABLE IF NOT EXISTS zones (
    id    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    price REAL NOT NULL CHECK (price >= 0)
);
CREATE TABLE IF NOT EXISTS clients (
    id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name TEXT NOT NULL,
    phone     TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS order_statuses (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id      INTEGER NOT NULL REFERENCES clients(id),
    address        TEXT NOT NULL CHECK (address <> ''),
    zone_id        INTEGER NOT NULL REFERENCES zones(id),
    courier_id     INTEGER REFERENCES couriers(id),
    status_id      INTEGER NOT NULL DEFAULT 1 REFERENCES order_statuses(id),
    delivery_price REAL NOT NULL CHECK (delivery_price >= 0),
    total          REAL NOT NULL CHECK (total >= 0),
    created_at     TEXT NOT NULL,   -- формат YYYY-MM-DD HH:MM
    finished_at    TEXT
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id  INTEGER NOT NULL REFERENCES dishes(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    price    REAL NOT NULL CHECK (price > 0),
    PRIMARY KEY (order_id, dish_id)
);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_courier ON orders(courier_id);

INSERT INTO roles VALUES (1, 'Администратор'), (2, 'Оператор'), (3, 'Курьер')
    ON CONFLICT DO NOTHING;
INSERT INTO courier_statuses VALUES (1, 'Свободен'), (2, 'На заказе'), (3, 'Офлайн')
    ON CONFLICT DO NOTHING;
INSERT INTO order_statuses VALUES (1, 'Новый'), (2, 'Готовится'), (3, 'В пути'),
    (4, 'Доставлен'), (5, 'Отменён') ON CONFLICT DO NOTHING;