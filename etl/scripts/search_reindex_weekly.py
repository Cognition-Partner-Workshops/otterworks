#!/usr/bin/env python3
# search_reindex_weekly.py - Weekly full reindex of MeiliSearch
# Originally Python 2.7, minimally ported to Python 3 in 2021
# Clears MeiliSearch indices, paginates through document-service and
# file-service APIs, bulk-indexes into MeiliSearch, validates counts
#
# Owner: Jake (data-team@otterworks.dev) -- Jake left mid-2020
# TODO ETL-112: Add retry logic for transient API failures (2019-12-20)
# TODO ETL-145: Use connection pooling for requests (deferred Q3 2020)
# TODO ETL-188: Add timeout handling everywhere (never done)

import configparser
import json
import sys
import time
from datetime import datetime

import requests


def wait_for_task(response, url, headers, operation, timeout=60, allow_missing_index=False):
    if allow_missing_index and response.status_code == 404 and response.json().get("code") == "index_not_found":
        return
    response.raise_for_status()
    task_uid = response.json().get("taskUid")
    if task_uid is None:
        raise RuntimeError("%s did not return a task UID" % operation)

    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        task_response = requests.get("%s/tasks/%s" % (url, task_uid), headers=headers, timeout=remaining)
        task_response.raise_for_status()
        task = task_response.json()
        status = task.get("status")
        if status == "succeeded":
            return
        if status in ("failed", "canceled"):
            error = task.get("error") or {}
            if allow_missing_index and status == "failed" and error.get("code") == "index_not_found":
                return
            raise RuntimeError("%s task %s %s: %s" % (operation, task_uid, status, error))
        time.sleep(min(1, max(0, deadline - time.monotonic())))

    raise RuntimeError("%s task %s timed out" % (operation, task_uid))


def main():
    print("[%s] search_reindex_weekly.py starting..." % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    # ---- Load config ----
    config = configparser.ConfigParser()
    config.read("/opt/etl/config.ini")

    document_service_url = config.get("services", "document_service_url")
    file_service_url = config.get("services", "file_service_url")
    meilisearch_url = config.get("services", "meilisearch_url")
    meilisearch_api_key = config.get("services", "meilisearch_api_key")

    documents_index = "documents"
    files_index = "files"
    bulk_batch_size = 500
    api_page_size = 100

    meili_headers = {"Content-Type": "application/json"}
    if meilisearch_api_key:
        meili_headers["Authorization"] = "Bearer %s" % meilisearch_api_key

    # ---- Clear existing indices ----
    print("[%s] Clearing MeiliSearch indices..." % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    for index_name in [documents_index, files_index]:
        resp = requests.delete(
            "%s/indexes/%s" % (meilisearch_url, index_name),
            headers=meili_headers,
        )
        wait_for_task(resp, meilisearch_url, meili_headers, "Delete %s" % index_name, allow_missing_index=True)

    # ---- Create indices ----
    for index_name in [documents_index, files_index]:
        resp = requests.post(
            "%s/indexes" % meilisearch_url,
            headers=meili_headers,
            data=json.dumps({"uid": index_name, "primaryKey": "id"}),
        )
        wait_for_task(resp, meilisearch_url, meili_headers, "Create %s" % index_name)
        print("[%s] Created index: %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), index_name))

    # ---- Configure documents index settings ----
    docs_settings = {
        "searchableAttributes": ["title", "content", "tags"],
        "filterableAttributes": ["type", "owner_id", "tags", "created_at", "updated_at"],
        "sortableAttributes": ["updated_at", "created_at"],
        "rankingRules": ["words", "typo", "proximity", "attribute", "sort", "exactness"],
    }
    resp = requests.patch(
        "%s/indexes/%s/settings" % (meilisearch_url, documents_index),
        headers=meili_headers,
        data=json.dumps(docs_settings),
    )
    wait_for_task(resp, meilisearch_url, meili_headers, "Configure %s" % documents_index)

    # ---- Configure files index settings ----
    files_settings = {
        "searchableAttributes": ["name", "tags", "mime_type"],
        "filterableAttributes": ["type", "owner_id", "mime_type", "folder_id", "tags", "created_at", "updated_at"],
        "sortableAttributes": ["updated_at", "created_at", "size"],
        "rankingRules": ["words", "typo", "proximity", "attribute", "sort", "exactness"],
    }
    resp = requests.patch(
        "%s/indexes/%s/settings" % (meilisearch_url, files_index),
        headers=meili_headers,
        data=json.dumps(files_settings),
    )
    wait_for_task(resp, meilisearch_url, meili_headers, "Configure %s" % files_index)

    print("[%s] MeiliSearch indices configured" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    # ---- Fetch and index documents ----
    print("[%s] Indexing documents from document-service..." % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    docs_indexed = 0
    page = 1

    while True:
        # No session reuse, no timeout, no retry -- just raw requests
        resp = requests.get(
            "%s/api/v1/documents" % document_service_url,
            params={"page": page, "size": api_page_size},
        )
        resp.raise_for_status()
        data = resp.json()
        documents = data.get("documents", data.get("items", []))

        if not documents:
            break

        batch = []
        for doc in documents:
            batch.append({
                "id": doc.get("document_id", doc.get("id", "")),
                "title": doc.get("title", ""),
                "content": doc.get("content", ""),
                "owner_id": doc.get("owner_id", ""),
                "tags": doc.get("tags", []),
                "type": "document",
                "created_at": doc.get("created_at"),
                "updated_at": doc.get("updated_at"),
            })

        index_resp = requests.post(
            "%s/indexes/%s/documents" % (meilisearch_url, documents_index),
            headers=meili_headers,
            data=json.dumps(batch),
        )
        wait_for_task(index_resp, meilisearch_url, meili_headers, "Index documents page %s" % page, timeout=120)
        docs_indexed += len(documents)

        if len(documents) < api_page_size:
            break
        page += 1

    print("[%s] Indexed %d documents into %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), docs_indexed, documents_index))

    # ---- Fetch and index files ----
    print("[%s] Indexing files from file-service..." % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    files_indexed = 0
    page = 1

    while True:
        resp = requests.get(
            "%s/api/v1/files" % file_service_url,
            params={"page": page, "page_size": api_page_size},
        )
        resp.raise_for_status()
        data = resp.json()
        files = data.get("files", data.get("items", []))

        if not files:
            break

        batch = []
        for f in files:
            batch.append({
                "id": f.get("file_id", f.get("id", "")),
                "name": f.get("file_name", f.get("name", "")),
                "owner_id": f.get("owner_id", ""),
                "mime_type": f.get("mime_type", ""),
                "folder_id": f.get("folder_id", ""),
                "size": f.get("size_bytes", f.get("size", 0)),
                "tags": f.get("tags", []),
                "type": "file",
                "created_at": f.get("created_at"),
                "updated_at": f.get("updated_at"),
            })

        index_resp = requests.post(
            "%s/indexes/%s/documents" % (meilisearch_url, files_index),
            headers=meili_headers,
            data=json.dumps(batch),
        )
        wait_for_task(index_resp, meilisearch_url, meili_headers, "Index files page %s" % page, timeout=120)
        files_indexed += len(files)

        if len(files) < api_page_size:
            break
        page += 1

    print("[%s] Indexed %d files into %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), files_indexed, files_index))

    # ---- Validate index counts ----
    print("[%s] Validating index counts..." % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    docs_stats = requests.get(
        "%s/indexes/%s/stats" % (meilisearch_url, documents_index),
        headers=meili_headers,
    )
    docs_stats.raise_for_status()
    docs_count = docs_stats.json().get("numberOfDocuments", 0)

    files_stats = requests.get(
        "%s/indexes/%s/stats" % (meilisearch_url, files_index),
        headers=meili_headers,
    )
    files_stats.raise_for_status()
    files_count = files_stats.json().get("numberOfDocuments", 0)

    print("[%s] Validation: documents=%d (expected %d), files=%d (expected %d)" % (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        docs_count, docs_indexed,
        files_count, files_indexed,
    ))

    if docs_count != docs_indexed:
        print("[%s] ERROR: Documents index count mismatch: %d != %d" % (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), docs_count, docs_indexed
        ))
        sys.exit(1)
    if files_count != files_indexed:
        print("[%s] ERROR: Files index count mismatch: %d != %d" % (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), files_count, files_indexed
        ))
        sys.exit(1)

    print("[%s] search_reindex_weekly.py completed successfully" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("[%s] FATAL: %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(e)))
        sys.exit(1)
