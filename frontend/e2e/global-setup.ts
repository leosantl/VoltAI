// frontend/e2e/global-setup.ts
import { request } from "@playwright/test";
import fs from "fs";
import path from "path";

const KEYCLOAK_BASE_URL = process.env.E2E_KEYCLOAK_BASE_URL ?? "http://localhost:8080";
const API_BASE_URL = process.env.E2E_API_BASE_URL ?? "http://localhost:8000";
const AUTH_FILE = path.join(__dirname, ".auth", "e2e-user.json");

export default async function globalSetup() {
  const keycloakContext = await request.newContext();
  const tokenResponse = await keycloakContext.post(
    `${KEYCLOAK_BASE_URL}/realms/voltai/protocol/openid-connect/token`,
    {
      form: {
        grant_type: "password",
        client_id: "voltai-api",
        client_secret: "dev-only-not-a-real-secret",
        username: "e2e@voltai.local",
        password: "E2ePassw0rd!",
        scope: "openid",
      },
    },
  );
  if (!tokenResponse.ok()) {
    throw new Error(`Keycloak login failed: ${tokenResponse.status()} ${await tokenResponse.text()}`);
  }
  const { id_token: idToken } = await tokenResponse.json();
  await keycloakContext.dispose();

  const apiContext = await request.newContext({ baseURL: API_BASE_URL });
  const loginResponse = await apiContext.post("/auth/session", { data: { id_token: idToken } });
  if (!loginResponse.ok()) {
    throw new Error(`/auth/session failed: ${loginResponse.status()} ${await loginResponse.text()}`);
  }

  fs.mkdirSync(path.dirname(AUTH_FILE), { recursive: true });
  await apiContext.storageState({ path: AUTH_FILE });
  await apiContext.dispose();
}
