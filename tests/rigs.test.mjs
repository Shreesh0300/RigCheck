import assert from "node:assert/strict";
import { test } from "node:test";
import { requestRigs, rigKey, hardwareInputs } from "../src/services/rigService.js";

test("diagnostic edits use a copy of saved hardware and leave budget and query independent", () => {
  const saved = Object.freeze({ profile_id: "one", updated_at: "v1", cpu: "CPU", gpu: "GPU", ram_gb: 16, free_storage_gb: 0 });
  const form = { budget: 500, query: "racing", ...hardwareInputs(saved) };
  form.ramSize = 8;
  assert.equal(saved.ram_gb, 16);
  Object.assign(form, hardwareInputs(saved));
  assert.deepEqual(form, { budget: 500, query: "racing", cpuModel: "CPU", gpuModel: "GPU", ramSize: 16, freeStorage: 0 });
  assert.equal(rigKey(saved), "one/v1");
  assert.notEqual(rigKey(saved), rigKey({ ...saved, updated_at: "v2" }));
  assert.equal(rigKey(null), "");
});

test("rig mutations send CSRF and propagate server conflicts", async t => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/rigs/a");
    assert.equal(options.headers["X-CSRF-Token"], "test");
    assert.equal(options.method, "PUT");
    assert.deepEqual(JSON.parse(options.body), { name: "Laptop" });
    return Response.json({ detail: "Rig changed" }, { status: 409 });
  });
  globalThis.document = { cookie: "rigcheck_csrf=test" };
  t.after(() => delete globalThis.document);
  await assert.rejects(requestRigs("PUT", "/a", { name: "Laptop" }), /Rig changed/);
});
