CREATE TABLE customers (
    id          INTEGER PRIMARY KEY,
    name        TEXT,
    email       TEXT,
    country     TEXT,
    signup_date DATE
);

CREATE TABLE orders (
    id           INTEGER PRIMARY KEY,
    customer_id  INTEGER,
    product_name TEXT,
    amount       FLOAT,
    order_date   DATE,
    FOREIGN KEY(customer_id) REFERENCES customers(id)
);
