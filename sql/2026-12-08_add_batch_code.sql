-- Restores a business name on batches (lost by the normalization). Run BEFORE
-- deploying the API that maps batch.code. Codes from the pre-migration dump
-- (futurekawa-20261208-103955-avant-normalisation.sql).
BEGIN;
ALTER TABLE batch ADD COLUMN code VARCHAR(20);
UPDATE batch b SET code = v.code
FROM (VALUES (1, 'LOT-BR-001'), (2, 'LOT-EQ-001'), (3, 'LOT-CB-001')) AS v(id, code)
WHERE b.id = v.id;
UPDATE batch SET code = 'LOT-' || id WHERE code IS NULL;
ALTER TABLE batch ALTER COLUMN code SET NOT NULL;
ALTER TABLE batch ADD CONSTRAINT batch_code_key UNIQUE (code);
SELECT id, code FROM batch ORDER BY id;
COMMIT;
