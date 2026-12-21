// frontend/e2e/tests/critical-path.spec.ts
import { test, expect } from "@playwright/test";

const API_BASE_URL = process.env.E2E_API_BASE_URL ?? "http://localhost:8000";

test.describe.serial("fluxo crítico ponta a ponta", () => {
  const suffix = Date.now();
  let siteId = "";
  let utilityAccountId = "";

  test("cadastro de unidade", async ({ page }) => {
    await page.goto("/sites/new");
    await page.getByLabel("Nome").fill(`E2E Site ${suffix}`);
    await page.getByLabel("Área (m²)").fill("500");
    await page.getByRole("button", { name: "Salvar unidade" }).click();
    await expect(page).toHaveURL(/\/sites\/[0-9a-f-]+$/);
    siteId = page.url().split("/sites/")[1];
    await expect(page.getByRole("heading", { name: `E2E Site ${suffix}` })).toBeVisible();
  });

  test("cadastro de conta de concessionária e medidor", async ({ page }) => {
    await page.goto(`/sites/${siteId}`);
    await page.getByLabel("Concessionária").fill(`E2E Energia ${suffix}`);
    await page.getByLabel("Número da conta").fill(`ACC-${suffix}`);
    await page.getByRole("button", { name: "Nova conta de concessionária" }).click();
    await expect(page.getByText(`E2E Energia ${suffix} — ACC-${suffix}`)).toBeVisible();

    // The real UI never surfaces the new utility account's id (SiteDetail only renders its
    // provider name/account number) -- fetched directly from the real API so the next two
    // segments (bill import, tariff creation) can reference it. Verified against
    // app/api/routes_utility_accounts.py: GET /utility-accounts?site_id=... is org-scoped and
    // permission-gated the same way the page itself already is (sites.read), so this reuses the
    // exact same authenticated session, never a shortcut around it.
    const utilityAccountsResponse = await page.request.get(
      `${API_BASE_URL}/utility-accounts?site_id=${siteId}`,
    );
    expect(utilityAccountsResponse.ok()).toBeTruthy();
    const utilityAccounts = await utilityAccountsResponse.json();
    utilityAccountId = utilityAccounts.find(
      (ua: { account_number: string }) => ua.account_number === `ACC-${suffix}`,
    ).id;

    await page.getByRole("link", { name: "Novo medidor" }).click();
    await expect(page).toHaveURL(new RegExp(`/meters/new\\?site_id=${siteId}`));
    await page.getByLabel("Número de série").fill(`SN-${suffix}`);
    await page.getByRole("button", { name: "Salvar medidor" }).click();
    await expect(page).toHaveURL(/\/meters$/);
    await expect(page.getByText(`SN-${suffix}`)).toBeVisible();
  });
});
