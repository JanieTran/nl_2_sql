-- How many customers are from Thailand?
SELECT COUNT(*) FROM customers WHERE country = 'Thailand';

-- What is the total order amount for each customer?
SELECT c.name, SUM(o.amount) AS total_amount
FROM customers c
JOIN orders o ON c.id = o.customer_id
GROUP BY c.id, c.name;

-- List all orders with customer names and product names.
SELECT o.id, c.name, o.product_name, o.amount, o.order_date
FROM orders o
JOIN customers c ON o.customer_id = c.id;

-- Who are the customers who signed up after 2024-01-01?
SELECT name, email, signup_date
FROM customers
WHERE signup_date > '2024-01-01';

-- Which customers have placed more than 5 orders?
SELECT c.name, COUNT(o.id) AS order_count
FROM customers c
JOIN orders o ON c.id = o.customer_id
GROUP BY c.id, c.name
HAVING COUNT(o.id) > 5;
