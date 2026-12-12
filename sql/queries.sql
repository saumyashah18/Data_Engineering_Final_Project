-- Q1 Which cities host the most events?
SELECT c.name AS city, COUNT(*) AS events, COUNT(DISTINCT e.source_id) AS sources
FROM events e JOIN venues v ON v.venue_id = e.venue_id
JOIN cities c ON c.city_id = v.city_id
GROUP BY c.name ORDER BY events DESC FETCH FIRST 10 ROWS ONLY;

-- Q2 Busiest weekday per source
WITH d AS (
  SELECT s.name AS source, to_char(e.start_date, 'FMDay') AS weekday, COUNT(*) AS events
  FROM events e JOIN sources s ON s.source_id = e.source_id
  WHERE e.start_date IS NOT NULL
  GROUP BY s.name, to_char(e.start_date, 'FMDay'))
SELECT source, weekday, events FROM (
  SELECT d.*, RANK() OVER (PARTITION BY source ORDER BY events DESC) AS r FROM d) t
WHERE r = 1;

-- Q3 Average price and free events per category (events with price info only)
SELECT cat.name_en AS category, COUNT(*) AS events_with_price,
       ROUND(AVG(p.price_min), 2) AS avg_price,
       COUNT(*) FILTER (WHERE e.is_free) AS free_events
FROM events e JOIN categories cat ON cat.category_id = e.category_id
JOIN ticket_prices p ON p.event_id = e.event_id
GROUP BY cat.name_en ORDER BY avg_price DESC;

-- Q4 Top 3 venues per source
SELECT * FROM (
  SELECT s.name AS source, v.name AS venue, COUNT(*) AS events,
         RANK() OVER (PARTITION BY s.name ORDER BY COUNT(*) DESC) AS rnk
  FROM events e JOIN venues v ON v.venue_id = e.venue_id
  JOIN sources s ON s.source_id = e.source_id
  WHERE v.name <> 'Unknown venue'
  GROUP BY s.name, v.name) t
WHERE rnk <= 3 ORDER BY source, rnk;

-- Q5 Category mix per source
SELECT s.name AS source, cat.name_en AS category, COUNT(*) AS events,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY s.name), 1) AS pct_of_source
FROM events e JOIN sources s ON s.source_id = e.source_id
JOIN categories cat ON cat.category_id = e.category_id
GROUP BY s.name, cat.name_en ORDER BY s.name, events DESC;

-- Q6 Venues that host at least 3 different categories
SELECT v.name AS venue, COUNT(*) AS events, COUNT(DISTINCT e.category_id) AS categories
FROM events e JOIN venues v ON v.venue_id = e.venue_id
WHERE v.name <> 'Unknown venue'
GROUP BY v.venue_id, v.name
HAVING COUNT(DISTINCT e.category_id) >= 3
ORDER BY categories DESC, events DESC;

-- Q7 Venues with more events than the average venue
WITH vc AS (
  SELECT v.venue_id, v.name, COUNT(*) AS events
  FROM events e JOIN venues v ON v.venue_id = e.venue_id
  WHERE v.name <> 'Unknown venue'
  GROUP BY v.venue_id, v.name)
SELECT name, events FROM vc
WHERE events > (SELECT AVG(events) FROM vc)
ORDER BY events DESC;