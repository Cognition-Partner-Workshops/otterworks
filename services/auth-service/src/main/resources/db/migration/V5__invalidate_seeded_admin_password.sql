-- Databases migrated before V1 stopped carrying a credential still hold the
-- bcrypt hash it used to seed. Replace it with a value no password verifies
-- against and revoke that account's refresh tokens. The hash is matched by its
-- MD5 so it does not have to appear here; an admin whose password has since
-- been changed is left alone.
WITH invalidated AS (
    UPDATE users
    SET password_hash = '!', updated_at = NOW()
    WHERE id = 'a0000000-0000-0000-0000-000000000001'
      AND md5(password_hash) = 'a015f44e73c0c6c1714cb3a335fc6988'
    RETURNING id
)
UPDATE refresh_tokens
SET revoked = true
WHERE user_id IN (SELECT id FROM invalidated);
