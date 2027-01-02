-- Run once as the Supabase project owner before deploying the updated API.
BEGIN;
CREATE TABLE IF NOT EXISTS cloudswift.paste_review_previews (
  ingest_id text PRIMARY KEY,
  expires_at bigint NOT NULL,
  payload text NOT NULL
);
ALTER TABLE cloudswift.paste_review_previews ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON cloudswift.paste_review_previews FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, DELETE ON cloudswift.paste_review_previews TO crm_app;
DROP POLICY IF EXISTS crm_preview_runtime ON cloudswift.paste_review_previews;
CREATE POLICY crm_preview_runtime ON cloudswift.paste_review_previews
  FOR ALL TO crm_app USING (true) WITH CHECK (true);
COMMIT;
