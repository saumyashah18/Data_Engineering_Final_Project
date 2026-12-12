DROP TABLE event_media CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ticket_prices CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS events CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS venues CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS cities CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS categories CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS sources CASCADE CONSTRAINTS;

CREATE TABLE sources (
  source_id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  base_url TEXT, robots_checked_at DATE);
CREATE TABLE cities (
  city_id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE categories (
  category_id SERIAL PRIMARY KEY, name_en TEXT UNIQUE NOT NULL, name_de TEXT);
CREATE TABLE venues (
  venue_id SERIAL PRIMARY KEY, name TEXT NOT NULL, address TEXT,
  city_id INT REFERENCES cities, UNIQUE (name, city_id));
CREATE TABLE events (
  event_id SERIAL PRIMARY KEY,
  source_id INT NOT NULL REFERENCES sources,
  venue_id INT REFERENCES venues,
  category_id INT REFERENCES categories,
  title TEXT NOT NULL, description TEXT,
  start_date DATE, end_date DATE, start_time TIME, end_time TIME,
  is_free BOOLEAN, category_inferred BOOLEAN DEFAULT FALSE,
  url TEXT NOT NULL, dedup_key TEXT, scraped_at TIMESTAMPTZ,
  UNIQUE (source_id, url));
CREATE TABLE ticket_prices (
  price_id SERIAL PRIMARY KEY,
  event_id INT NOT NULL REFERENCES events ON DELETE CASCADE,
  price_min NUMERIC(8,2), price_max NUMERIC(8,2), currency CHAR(3) DEFAULT 'EUR');
CREATE TABLE event_media (
  media_id SERIAL PRIMARY KEY,
  event_id INT NOT NULL REFERENCES events ON DELETE CASCADE,
  media_type TEXT DEFAULT 'image', hdfs_path TEXT NOT NULL,
  sha256 TEXT, width INT, height INT, bytes BIGINT);
CREATE INDEX idx_events_start_date ON events (start_date);
CREATE INDEX idx_events_dedup_key ON events (dedup_key);