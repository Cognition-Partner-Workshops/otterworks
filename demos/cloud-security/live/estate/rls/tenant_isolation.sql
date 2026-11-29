DO $migration$
BEGIN
    ALTER TABLE isolation.documents ENABLE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_read ON isolation.documents;
    CREATE POLICY tenant_read ON isolation.documents
        FOR SELECT TO tenant_a, tenant_b
        USING (tenant = current_user);
END
$migration$;
