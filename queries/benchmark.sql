
-- Q1: How many artists are there?
SELECT COUNT(*) AS total_artists
FROM artist;


-- Q2: Show all albums by AC/DC.
SELECT
    ar.name AS artist_name,
    al.title AS album_title
FROM artist ar
JOIN album al
    ON ar.artist_id = al.artist_id
WHERE ar.name = 'AC/DC'
ORDER BY al.title;


-- Q3: Show the 10 most expensive tracks.
SELECT
    name AS track_name,
    unit_price
FROM track
ORDER BY unit_price DESC, track_id
LIMIT 10;


-- Q4: Show total spending by each customer.
SELECT
    c.customer_id,
    c.first_name,
    c.last_name,
    COALESCE(SUM(i.total), 0) AS total_spending
FROM customer c
LEFT JOIN invoice i
    ON c.customer_id = i.customer_id
GROUP BY
    c.customer_id,
    c.first_name,
    c.last_name
ORDER BY total_spending DESC;


-- Q5: Find the top 5 artists by number of tracks.
q


-- Q6: Show monthly revenue.
SELECT
    DATE_TRUNC('month', invoice_date) AS invoice_month,
    SUM(total) AS monthly_revenue
FROM invoice
GROUP BY DATE_TRUNC('month', invoice_date)
ORDER BY invoice_month;


-- Q7: Find the top 5 genres by track count.
SELECT
    g.name AS genre_name,
    COUNT(t.track_id) AS total_tracks
FROM genre g
JOIN track t
    ON g.genre_id = t.genre_id
GROUP BY
    g.genre_id,
    g.name
ORDER BY total_tracks DESC, g.name
LIMIT 5;


-- Q8: Find customers who have never made a purchase.
SELECT
    c.customer_id,
    c.first_name,
    c.last_name
FROM customer c
LEFT JOIN invoice i
    ON c.customer_id = i.customer_id
WHERE i.invoice_id IS NULL;


-- Q9: Find the top 5 countries by total sales.
SELECT
    billing_country,
    SUM(total) AS total_sales
FROM invoice
GROUP BY billing_country
ORDER BY total_sales DESC
LIMIT 5;


-- Q10: Count customers handled by each employee.
SELECT
    e.employee_id,
    e.first_name,
    e.last_name,
    COUNT(c.customer_id) AS total_customers
FROM employee e
LEFT JOIN customer c
    ON e.employee_id = c.support_rep_id
GROUP BY
    e.employee_id,
    e.first_name,
    e.last_name
ORDER BY total_customers DESC;
