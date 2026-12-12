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