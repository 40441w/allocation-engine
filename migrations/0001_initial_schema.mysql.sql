-- 迁移 0001 · 初始 schema（MySQL 8 / InnoDB / utf8mb4）
-- 与 SQLite 版（0001_initial_schema.sqlite.sql）保持同一逻辑模型，仅方言不同。
-- 语句之间以分号分隔；本项目迁移内不出现内嵌分号，runner 直接按 ';' 切分。

CREATE TABLE stores (
    store_id   INT PRIMARY KEY,
    store_name VARCHAR(50) NOT NULL,
    city       VARCHAR(20) NOT NULL,
    capacity   INT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE skus (
    sku_id      INT PRIMARY KEY,
    sku_name    VARCHAR(50) NOT NULL,
    category    VARCHAR(20) NOT NULL,
    buyout_cost DECIMAL(10,2) NOT NULL,
    list_price  DECIMAL(10,2) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE sales (
    dt        DATE NOT NULL,
    store_id  INT NOT NULL,
    sku_id    INT NOT NULL,
    qty       INT NOT NULL,
    price     DECIMAL(10,2) NOT NULL,
    on_promo  TINYINT NOT NULL,
    PRIMARY KEY (dt, store_id, sku_id),
    INDEX idx_store_sku (store_id, sku_id),
    INDEX idx_dt (dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE inventory (
    store_id INT NOT NULL,
    sku_id   INT NOT NULL,
    on_hand  INT NOT NULL,
    PRIMARY KEY (store_id, sku_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
