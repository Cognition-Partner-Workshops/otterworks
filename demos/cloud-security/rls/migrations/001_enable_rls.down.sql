DROP POLICY IF EXISTS documents_tenant_isolation ON isolation.documents;
ALTER TABLE isolation.documents DISABLE ROW LEVEL SECURITY;
