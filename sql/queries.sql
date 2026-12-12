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