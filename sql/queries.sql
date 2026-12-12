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