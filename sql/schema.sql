CREATE TABLE sources (source_id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  base_url TEXT, robots_checked_at DATE);
CREATE TABLE categories (category_id SERIAL PRIMARY KEY, name_de TEXT UNIQUE NOT NULL, name_en TEXT);
CREATE TABLE venues (venue_id SERIAL PRIMARY KEY, name TEXT NOT NULL, city TEXT,
  postcode TEXT, address TEXT, UNIQUE (name, city));
CREATE TABLE organizers (organizer_id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, type TEXT);
CREATE TABLE events (
  event_id SERIAL PRIMARY KEY,
  source_id INT REFERENCES sources, venue_id INT REFERENCES venues,
  organizer_id INT REFERENCES organizers, category_id INT REFERENCES categories,
  title TEXT NOT NULL, description TEXT, start_ts TIMESTAMP, end_ts TIMESTAMP,
  is_free BOOLEAN, url TEXT, dedup_key TEXT, scraped_at TIMESTAMP, poster_path TEXT,
  UNIQUE (source_id, url));
CREATE TABLE ticket_prices (price_id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events ON DELETE CASCADE,
  price_min NUMERIC(8,2), price_max NUMERIC(8,2), currency CHAR(3) DEFAULT 'EUR', price_note TEXT);
CREATE TABLE event_media (media_id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events ON DELETE CASCADE,
  media_type TEXT, hdfs_path TEXT, bytes BIGINT);
CREATE INDEX idx_events_dedup_key ON events (dedup_key);
CREATE INDEX idx_events_start_ts ON events (start_ts);