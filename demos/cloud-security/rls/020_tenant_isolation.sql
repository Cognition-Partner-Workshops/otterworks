BEGIN;

ALTER TABLE isolation.documents ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_read ON isolation.documents
    FOR SELECT TO tenant_a, tenant_b
    USING (tenant = current_user);

COMMIT;
