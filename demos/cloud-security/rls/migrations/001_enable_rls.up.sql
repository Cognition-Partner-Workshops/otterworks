ALTER TABLE isolation.documents ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS documents_tenant_isolation ON isolation.documents;
CREATE POLICY documents_tenant_isolation ON isolation.documents
    FOR ALL
    USING (tenant = current_user)
    WITH CHECK (tenant = current_user);
