-- Q5 Category mix per source
SELECT s.name AS source, cat.name_en AS category, COUNT(*) AS events,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY s.name), 1) AS pct_of_source
FROM events e JOIN sources s ON s.source_id = e.source_id
JOIN categories cat ON cat.category_id = e.category_id
GROUP BY s.name, cat.name_en ORDER BY s.name, events DESC;