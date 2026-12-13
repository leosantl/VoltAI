// frontend/lib/api.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import { apiFetch } from "./api";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("apiFetch", () => {
  it("sends credentials and the given method/body to the API base URL", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 200 })
    );
    vi.stubGlobal("fetch", mockFetch);

    const result = await apiFetch("/sites", { method: "POST", json: { name: "X" } });

    expect(mockFetch).toHaveBeenCalledWith(
      "http://localhost:8000/sites",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({ name: "X" }),
      })
    );
    expect(result).toEqual({ ok: true });
  });

  it("throws with the response status when the API returns an error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "nope" }), { status: 422 }))
    );
    await expect(apiFetch("/sites", { method: "POST", json: {} })).rejects.toThrow("422");
  });
});
