CREATE TABLE events AS
SELECT row_number() OVER () AS event_id,
       uid, item_id, timestamp, event_type, is_organic,
       played_ratio_pct, track_length_seconds
FROM read_parquet('yambda_50m_flat.parquet');

CREATE TABLE users (uid UINTEGER PRIMARY KEY);
INSERT INTO users SELECT DISTINCT uid FROM events;

CREATE TABLE tracks (item_id UINTEGER PRIMARY KEY);
INSERT INTO tracks SELECT DISTINCT item_id FROM events;

CREATE TABLE track_artists AS
SELECT DISTINCT m.item_id, m.artist_id
FROM read_parquet('artist_item_mapping.parquet') AS m
SEMI JOIN tracks AS t USING (item_id)
WHERE m.artist_id IS NOT NULL;

CREATE TABLE track_albums AS
SELECT DISTINCT m.item_id, m.album_id
FROM read_parquet('album_item_mapping.parquet') AS m
SEMI JOIN tracks AS t USING (item_id)
WHERE m.album_id IS NOT NULL;

CREATE VIEW listens AS
SELECT * FROM events WHERE event_type = 'listen';
