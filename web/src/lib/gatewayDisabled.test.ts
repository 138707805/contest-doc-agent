import { describe, expect, it } from "vitest";
import { onRequest } from "../../functions/api/v1/chat/completions";

describe("/api/v1/chat/completions", () => {
  it("is disabled: always 403 JSON", async () => {
    const res = onRequest();
    expect(res.status).toBe(403);
    expect((await res.json()).error.code).toBe("endpoint_disabled");
  });
});
