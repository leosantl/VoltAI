// frontend/e2e/tests/auth.spec.ts
import { test, expect, request } from "@playwright/test";

const API_BASE_URL = process.env.E2E_API_BASE_URL ?? "http://localhost:8000";

test.describe("autenticação (ver ADR-0030: sem UI de login nesta fase, ver tambem seção 10 de docs/security-review.md)", () => {
  test("uma chamada à API sem cookie de sessão é rejeitada", async () => {
    const anonymousContext = await request.newContext();
    const response = await anonymousContext.get(`${API_BASE_URL}/sites`);
    expect(response.status()).toBe(401);
    await anonymousContext.dispose();
  });

  test("uma sessão autenticada acessa uma tela protegida e carrega dados reais", async ({ page }) => {
    await page.goto("/sites");
    await expect(page.getByRole("heading", { name: "Unidades" })).toBeVisible();
  });
});
