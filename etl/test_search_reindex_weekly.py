import json
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ops_replay import local_config


SCRIPT = Path(__file__).with_name("scripts") / "search_reindex_weekly.py"


class SearchReindexTest(unittest.TestCase):
    def run_reindex(self, settings_status="succeeded", delete_missing=False):
        config = local_config()
        config.read_dict({
            "services": {
                "document_service_url": "http://documents.test",
                "file_service_url": "http://files.test",
                "meilisearch_url": "http://search.test",
                "meilisearch_api_key": "",
            },
        })
        requests = Mock()
        indexed = {}
        clock = [0]

        def response(payload):
            result = Mock(ok=True, status_code=200)
            result.json.return_value = payload
            return result

        def get(url, **kwargs):
            if url == "http://documents.test/api/v1/documents":
                return response({"items": [{"id": "doc-1", "title": "Draft"}]})
            if url == "http://files.test/api/v1/files":
                return response({"files": [{"file_id": "file-1", "file_name": "draft.txt"}]})
            if url.endswith("/stats"):
                return response({"numberOfDocuments": len(indexed.get(url.split("/")[-2], []))})
            if "/tasks/" in url:
                if url.endswith("/tasks/0") and delete_missing:
                    return response({"status": "failed", "error": {"code": "index_not_found"}})
                if url.endswith("/tasks/1"):
                    if settings_status == "enqueued":
                        clock[0] += 60
                    return response({"status": settings_status, "error": {"message": "settings rejected"}})
                return response({"status": "succeeded"})
            raise AssertionError(url)

        def post(url, *, data, **kwargs):
            if url.endswith("/documents"):
                indexed[url.split("/")[-2]] = json.loads(data)
            return response({"taskUid": 2})

        requests.get.side_effect = get
        requests.post.side_effect = post
        requests.delete.return_value = response({"taskUid": 0})
        requests.patch.return_value = response({"taskUid": 1})

        with patch.dict(sys.modules, {"requests": requests}), patch(
            "configparser.ConfigParser", return_value=config
        ), patch("time.monotonic", side_effect=lambda: clock[0]), patch("time.sleep"):
            try:
                runpy.run_path(str(SCRIPT), run_name="__main__")
            except SystemExit as exc:
                return exc.code, indexed
        return 0, indexed

    def test_successful_tasks_publish_documents_and_files(self):
        exit_code, indexed = self.run_reindex()
        self.assertEqual(exit_code, 0)
        self.assertEqual([doc["id"] for doc in indexed["documents"]], ["doc-1"])
        self.assertEqual([file["id"] for file in indexed["files"]], ["file-1"])

    def test_rejected_settings_fail_even_when_counts_would_match(self):
        for status in ("failed", "canceled", "enqueued"):
            with self.subTest(status=status):
                exit_code, indexed = self.run_reindex(settings_status=status)
                self.assertEqual(exit_code, 1)
                self.assertEqual(indexed, {})

    def test_missing_indexes_can_be_created(self):
        exit_code, indexed = self.run_reindex(delete_missing=True)
        self.assertEqual(exit_code, 0)
        self.assertEqual(set(indexed), {"documents", "files"})
