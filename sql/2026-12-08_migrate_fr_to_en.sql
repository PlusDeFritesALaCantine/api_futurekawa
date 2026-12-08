-- One-shot migration: French schema (pays/lots/mesures/alertes) -> English schema
-- (countries/batches/measures/alerts), data included. Run once, with the API stopped.
-- DDL generated from app/models.py (PostgreSQL dialect).
BEGIN;

-- Dead tables: empty English copies created by an earlier deploy, and the unused
-- normalised model created by the MQTT broker's ORM.
DROP TABLE IF EXISTS alerts, measures, batches, countries, lot, warehouse, exploitation, country CASCADE;

CREATE TABLE countries (
	slug VARCHAR(20) NOT NULL,
	name VARCHAR(60) NOT NULL,
	ideal_temperature FLOAT NOT NULL,
	temperature_tolerance FLOAT NOT NULL,
	ideal_humidity FLOAT NOT NULL,
	humidity_tolerance FLOAT NOT NULL,
	shelf_life_days INTEGER NOT NULL,
	manager_email VARCHAR(120) NOT NULL,
	alerts_enabled BOOLEAN NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
	PRIMARY KEY (slug)
);
CREATE TABLE batches (
	id VARCHAR(50) NOT NULL,
	country VARCHAR(50) NOT NULL,
	farm VARCHAR(100) NOT NULL,
	warehouse_id VARCHAR(50) NOT NULL,
	storage_date DATE NOT NULL,
	status VARCHAR(20),
	PRIMARY KEY (id),
	CONSTRAINT ck_batch_status CHECK (status IN ('compliant', 'expired')),
	FOREIGN KEY(country) REFERENCES countries (slug)
);
CREATE TABLE measures (
	id VARCHAR(50) NOT NULL,
	warehouse_id VARCHAR(50) NOT NULL,
	temperature FLOAT NOT NULL,
	humidity FLOAT NOT NULL,
	timestamp TIMESTAMP WITH TIME ZONE DEFAULT now(),
	batch_id VARCHAR(50),
	PRIMARY KEY (id),
	FOREIGN KEY(batch_id) REFERENCES batches (id)
);
CREATE INDEX idx_measure_warehouse_ts ON measures (warehouse_id, timestamp);
CREATE INDEX idx_measure_batch ON measures (batch_id);
CREATE TABLE alerts (
	id VARCHAR(50) NOT NULL,
	country VARCHAR(50) NOT NULL,
	warehouse_id VARCHAR(50) NOT NULL,
	batch_id VARCHAR(50),
	measure_id VARCHAR(50),
	type VARCHAR(20) NOT NULL,
	severity VARCHAR(20) NOT NULL,
	message VARCHAR(255) NOT NULL,
	dedup_key VARCHAR(200) NOT NULL,
	triggered_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
	emailed_at TIMESTAMP WITH TIME ZONE,
	acknowledged_at TIMESTAMP WITH TIME ZONE,
	acknowledged_by VARCHAR(120),
	resolved_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(country) REFERENCES countries (slug),
	FOREIGN KEY(batch_id) REFERENCES batches (id),
	FOREIGN KEY(measure_id) REFERENCES measures (id)
);
CREATE UNIQUE INDEX idx_alert_open_unique ON alerts (dedup_key) WHERE resolved_at IS NULL;
CREATE INDEX ix_alerts_country ON alerts (country);
CREATE INDEX idx_alert_country_open ON alerts (country, resolved_at);

-- Value translation. Warehouse ids (entrepot-bresil-1) are kept: the MQTT
-- subscriber derives them from the topic names, which do not change.
CREATE TEMP TABLE slug_map (fr text PRIMARY KEY, en text, name text);
INSERT INTO slug_map VALUES
	('bresil', 'brazil', 'Brazil'), ('equateur', 'ecuador', 'Ecuador'), ('colombie', 'colombia', 'Colombia');

INSERT INTO countries
SELECT m.en, m.name, p.temperature_ideale, p.temperature_tolerance, p.humidite_ideale,
       p.humidite_tolerance, p.peremption_jours, p.email_responsable, p.alertes_actives, p.maj_le
FROM pays p JOIN slug_map m ON m.fr = p.slug;

INSERT INTO batches
SELECT l.id, m.en, l.exploitation, l.entrepot_id, l.date_stockage,
       CASE l.statut WHEN 'perime' THEN 'expired' WHEN 'périmé' THEN 'expired' ELSE 'compliant' END
FROM lots l JOIN slug_map m ON m.fr = l.pays;

INSERT INTO measures SELECT id, entrepot_id, temperature, humidity, timestamp, lot_id FROM mesures;

INSERT INTO alerts
SELECT a.id, m.en, a.entrepot_id, a.lot_id, a.mesure_id,
       CASE a.type WHEN 'humidite' THEN 'humidity' WHEN 'peremption' THEN 'expiration' ELSE a.type END,
       CASE a.severite WHEN 'critique' THEN 'critical' WHEN 'bas' THEN 'low' ELSE a.severite END,
       a.message,
       regexp_replace(regexp_replace(a.cle_dedup, '^humidite:', 'humidity:'), '^peremption:', 'expiration:'),
       a.declenchee_le, a.email_envoye_le, a.acquittee_le, a.acquittee_par, a.resolue_le
FROM alertes a JOIN slug_map m ON m.fr = a.pays;

-- Every source row must have made it across, otherwise roll everything back.
DO $$
BEGIN
	IF (SELECT count(*) FROM countries) <> (SELECT count(*) FROM pays)
	OR (SELECT count(*) FROM batches)   <> (SELECT count(*) FROM lots)
	OR (SELECT count(*) FROM measures)  <> (SELECT count(*) FROM mesures)
	OR (SELECT count(*) FROM alerts)    <> (SELECT count(*) FROM alertes) THEN
		RAISE EXCEPTION 'row count mismatch, migration aborted';
	END IF;
END $$;

DROP TABLE alertes, mesures, lots, pays;
COMMIT;
