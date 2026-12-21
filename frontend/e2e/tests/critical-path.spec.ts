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

  test("importação e auditoria de fatura", async ({ page }) => {
    // The bill-confirm route (POST /energy-bills/{id}/confirm, see app/api/routes_bills.py)
    // rejects any field with confidence below settings.bill_review_confidence_threshold (0.8) --
    // including `tariff_id`, which the import route sets to confidence 0.0 whenever no Tariff
    // row matches the utility account for the bill's issue_date. The real UI has no tariffs
    // page to create one from (not part of this journey), so a tariff is registered directly via
    // the real, permission-gated API (tariffs.write, which org_admin has) before import --
    // this is 100% real backend logic, exercised the same way a tariffs UI would exercise it.
    const tariffResponse = await page.request.post(`${API_BASE_URL}/tariffs`, {
      data: {
        utility_account_id: utilityAccountId,
        modality: "convencional",
        effective_from: "2020-01-01",
      },
    });
    expect(tariffResponse.ok()).toBeTruthy();

    await page.goto("/bills/import");
    // selectOption() has no overload accepting a bare RegExp (verified against
    // node_modules/playwright-core/types/types.d.ts) -- the option label is known exactly here
    // (ImportBillForm.tsx renders `${utility_provider_name} — ${account_number}`), so an exact
    // `{ label }` match is used instead.
    await page.getByLabel("Conta de concessionária").selectOption({
      label: `E2E Energia ${suffix} — ACC-${suffix}`,
    });

    const csvContent =
      "reference_month,issue_date,due_date,total_amount,total_consumption,unit," +
      "declared_tariff_modality,line_description,line_category,line_quantity,line_unit," +
      "line_unit_price,line_amount\n" +
      "2027-06-01,2027-06-10,2027-06-20,1000.00,500,kWh,convencional,Consumo,energy,500,kWh,2.00,1000.00\n";
    await page.setInputFiles("#bill-file", {
      name: "bill.csv", mimeType: "text/csv", buffer: Buffer.from(csvContent),
    });
    await page.getByRole("button", { name: "Importar fatura" }).click();
    await expect(page.getByText(/Importação concluída/)).toBeVisible();

    await page.goto("/bills/review");
    await page.getByRole("link", { name: "Revisar" }).first().click();
    await page.getByRole("button", { name: "Confirmar fatura" }).click();
    await expect(page.getByText("audited")).toBeVisible();
  });

  test("visualização de dashboard", async ({ page }) => {
    await page.goto(`/dashboard/${siteId}`);
    await expect(page.getByRole("heading", { name: "Dashboard de consumo" })).toBeVisible();
  });
});
