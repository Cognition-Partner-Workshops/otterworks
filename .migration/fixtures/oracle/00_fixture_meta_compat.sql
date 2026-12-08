-- Fixture-assembly shim (part of the migration fixture, not the golden DDL).
--
-- In the real Oracle billing deployment, startup/00_init.sh creates
-- fixture_meta before running the schema scripts. The plugin's fixture harness
-- (skills/schema-modeling/docker-compose.local.yml) runs only the DDL dir's
-- *.sql files, so without this shim 04_upgrade_static.sql fails with
-- ORA-00942 (table FIXTURE.FIXTURE_META does not exist) and
-- mmp_fixture_meta.scripts_failed never reaches 0. Shape mirrors the
-- deployment's CREATE TABLE exactly; guarded so re-runs are no-ops.
-- Sorts first in the fixture DDL dir (name order).
WHENEVER SQLERROR EXIT SQL.SQLCODE

DECLARE
    already_there NUMBER;
BEGIN
    SELECT COUNT(*) INTO already_there
      FROM user_tables
     WHERE table_name = 'FIXTURE_META';
    IF already_there = 0 THEN
        EXECUTE IMMEDIATE
            'CREATE TABLE fixture_meta (
                marker        VARCHAR2(100),
                value         VARCHAR2(100),
                initialized_at TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
            )';
    END IF;
END;
/

EXIT;
