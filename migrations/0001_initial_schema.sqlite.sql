-- 迁移 0001 · 初始 schema（SQLite）
-- 与 MySQL 版（0001_initial_schema.mysql.sql）保持同一逻辑模型，仅方言不同：
-- SQLite 不支持 CREATE TABLE 内联 INDEX，索引拆成独立语句。

CREATE TABLE stores (
    store_id   INTEGER PRIMARY KEY,
    store_name TEXT NOT NULL,
    city       TEXT NOT NULL,
    capacity   INTEGER NOT NULL
);

CREATE TABLE skus (
    sku_id      INTEGER PRIMARY KEY,
    sku_name    TEXT NOT NULL,
    category    TEXT NOT NULL,
    buyout_cost REAL NOT NULL,
    list_price  REAL NOT NULL
);

CREATE TABLE sales (
    dt       DATE NOT NULL,
    store_id INTEGER NOT NULL,
    sku_id   INTEGER NOT NULL,
    qty      INTEGER NOT NULL,
    price    REAL NOT NULL,
    on_promo INTEGER NOT NULL,
    PRIMARY KEY (dt, store_id, sku_id)
);

CREATE INDEX idx_store_sku ON sales(store_id, sku_id);

CREATE INDEX idx_dt ON sales(dt);

CREATE TABLE inventory (
    store_id INTEGER NOT NULL,
    sku_id   INTEGER NOT NULL,
    on_hand  INTEGER NOT NULL,
    PRIMARY KEY (store_id, sku_id)
);
