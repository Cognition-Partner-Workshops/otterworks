"""Run-scoped migration machinery for the Oracle -> MongoDB Atlas run.

`.migration/` holds the contracts and evidence (policy, read-only); this package
holds the executable machinery. `migration.loader` is the run's one shared
loader/seed entry point: every batch loads through it, never a private copy.
"""
