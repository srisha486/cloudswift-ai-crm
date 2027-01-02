-- Optional one-time setup by the project owner. Run only after the initial read-only check.
-- This creates a new role without a password. Set it privately before using the role.
BEGIN;
CREATE ROLE crm_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA cloudswift TO crm_app;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['clients','client_identifiers','conversations','deals','conversation_deals','tasks','extraction_evidence','deal_scores','paste_changes','approval_queue','approval_audit','crm_records','live_sync_checkpoint'] LOOP
    EXECUTE format('GRANT SELECT, INSERT ON cloudswift.%I TO crm_app', t);
    EXECUTE format('CREATE POLICY crm_runtime ON cloudswift.%I FOR ALL TO crm_app USING (true) WITH CHECK (true)',t);
  END LOOP;
END $$;
GRANT UPDATE ON cloudswift.deals, cloudswift.deal_scores, cloudswift.approval_queue, cloudswift.crm_records, cloudswift.live_sync_checkpoint TO crm_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA cloudswift TO crm_app;
COMMIT;
