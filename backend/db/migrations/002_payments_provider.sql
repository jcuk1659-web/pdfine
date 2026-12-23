-- YooKassa payment ids. Applied from init_db if columns are missing.
ALTER TABLE payments ADD COLUMN pack_id TEXT NOT NULL DEFAULT '';
ALTER TABLE payments ADD COLUMN provider_payment_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_provider_payment_id ON payments (provider_payment_id);
