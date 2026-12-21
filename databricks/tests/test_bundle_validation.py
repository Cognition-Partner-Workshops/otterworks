"""Static and structural validation of the Databricks Asset Bundle (offline, no workspace needed)."""

from __future__ import annotations

from pathlib import Path

import yaml

DATABRICKS_ROOT = Path(__file__).resolve().parents[1]


def test_databricks_bundle_yaml_structure_and_variables():
    bundle = yaml.safe_load((DATABRICKS_ROOT / "databricks.yml").read_text(encoding="utf-8"))
    assert bundle["bundle"]["name"] == "otterworks-data-platform"
    for var in ("workspace_host", "catalog", "schema_prefix", "delta_root", "landing_dir", "load_date"):
        assert var in bundle["variables"], f"missing bundle variable {var}"
    assert "local" in bundle["targets"] and "dev" in bundle["targets"] and "prod" in bundle["targets"]
    # Ensure no live credentials or tokens are hardcoded
    raw = (DATABRICKS_ROOT / "databricks.yml").read_text(encoding="utf-8")
    assert "dapi" not in raw.lower()
    assert "placeholder.invalid" in raw


def test_bundle_resource_tasks_resolve_to_existing_python_files():
    resources_dir = DATABRICKS_ROOT / "resources"
    resource_files = sorted(resources_dir.glob("*.yml"))
    assert len(resource_files) == 2

    all_jobs = {}
    for rf in resource_files:
        doc = yaml.safe_load(rf.read_text(encoding="utf-8"))
        for job_key, job_def in doc["resources"]["jobs"].items():
            assert job_key not in all_jobs, f"duplicate job key {job_key}"
            all_jobs[job_key] = job_def
            task_keys = {t["task_key"] for t in job_def["tasks"]}
            for task in job_def["tasks"]:
                for dep in task.get("depends_on", []):
                    assert dep["task_key"] in task_keys, f"broken dependency {dep} in {job_key}"
                py_rel = task["spark_python_task"]["python_file"]
                py_abs = (rf.parent / py_rel).resolve()
                assert py_abs.exists(), f"missing python_file {py_abs} referenced by {job_key}.{task['task_key']}"

    # 3 Informatica workflows + 5 Spark jobs = 8 jobs total
    assert set(all_jobs.keys()) == {
        "wf_sfx_content_daily",
        "wf_sfx_billing_daily",
        "wf_sfx_audit_daily",
        "spark_billing_daily",
        "spark_documents_daily",
        "spark_documents_hourly",
        "spark_users_daily",
        "spark_audit_daily",
    }

    # Verify stale docs_folder_legacy_report is excluded
    all_task_keys = {t["task_key"] for j in all_jobs.values() for t in j["tasks"]}
    assert "docs_folder_legacy_report" not in all_task_keys
    # Verify disabled s_m_SFX_TEAM_MEMBER is not scheduled in wf_sfx_content_daily
    assert "s_m_SFX_TEAM_MEMBER" not in {t["task_key"] for t in all_jobs["wf_sfx_content_daily"]["tasks"]}
    # Total active scheduled tasks: 19 Informatica + 29 Spark = 48
    assert len(all_task_keys) == 48
