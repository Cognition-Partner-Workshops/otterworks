// @vitest-environment node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import lockfile from "../../package-lock.json";

const iosPath = new URL("../../mobile/ios/App/", import.meta.url);
const version = lockfile.packages["node_modules/@capacitor/core"].version;

describe("Capacitor dependency pins", () => {
  it("keeps all npm packages aligned on a release patched for GHSA-rvm3-566m-v7fv", () => {
    expect(version).toMatch(/^\d+\.\d+\.\d+$/);
    const [major, minor, patch] = version.split(".").map(Number);
    expect(major > 8 || (major === 8 && (minor > 4 || (minor === 4 && patch >= 3)))).toBe(true);

    for (const name of ["android", "cli", "ios"] as const) {
      expect(lockfile.packages[`node_modules/@capacitor/${name}`].version, name).toBe(version);
    }
  });

  it("keeps the iOS manifest and both SwiftPM resolutions on the npm release", () => {
    const manifest = readFileSync(new URL("CapApp-SPM/Package.swift", iosPath), "utf8");
    expect(manifest).toContain(`capacitor-swift-pm.git", exact: "${version}"`);

    const resolutions = [
      "CapApp-SPM/Package.resolved",
      "App.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved",
    ].map((path) => {
      const { pins } = JSON.parse(readFileSync(new URL(path, iosPath), "utf8")) as {
        pins: Array<{ identity: string; state: { version: string; revision: string } }>;
      };
      const state = pins.find((pin) => pin.identity === "capacitor-swift-pm")?.state;
      expect(state?.version, path).toBe(version);
      expect(state?.revision, path).toMatch(/^[a-f0-9]{40}$/);
      return state?.revision;
    });
    expect(resolutions[0]).toBe(resolutions[1]);
  });
});
