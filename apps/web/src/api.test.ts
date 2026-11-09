import { afterEach, expect, test, vi } from "vitest";

import { createIdempotencyKey } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

test("creates an idempotency key outside a secure browser context", () => {
  vi.stubGlobal("crypto", {});

  expect(createIdempotencyKey()).toMatch(/^console-\d+-[a-z0-9]+$/);
});
