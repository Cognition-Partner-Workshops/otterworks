import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { billingServer as server } from "@/test-setup";
import { filesApi } from "./api";

describe("file readiness responses", () => {
  it("defaults legacy metadata to ready", async () => {
    server.use(http.get("/api/v1/files/legacy", () => HttpResponse.json({
      id: "legacy",
      name: "Legacy file",
    })));

    await expect(filesApi.get("legacy")).resolves.toMatchObject({
      status: "ready",
      readyAt: null,
      statusReason: null,
    });
  });

  it("preserves readiness fields on files returned from the list", async () => {
    server.use(http.get("/api/v1/files", () => HttpResponse.json({
      files: [
        { id: "1", name: "First", status: "processing", ready_at: null },
        { id: "2", name: "Second", status: "failed", status_reason: "Size mismatch" },
      ],
    })));

    const { data } = await filesApi.list();
    expect(data).toMatchObject([
      { status: "processing", readyAt: null, statusReason: null },
      { status: "failed", readyAt: null, statusReason: "Size mismatch" },
    ]);
  });

  it("reads status from the per-file endpoint and camelCases the response", async () => {
    server.use(http.get("/api/v1/files/1/status", () => HttpResponse.json({
      file_id: "1",
      status: "ready",
      ready_at: "2026-11-30T12:00:00Z",
      status_reason: null,
    })));

    await expect(filesApi.getStatus("1")).resolves.toEqual({
      fileId: "1",
      status: "ready",
      readyAt: "2026-11-30T12:00:00Z",
      statusReason: null,
    });
  });
});
