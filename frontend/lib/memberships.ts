// frontend/lib/memberships.ts
import { apiFetch } from "./api";

export interface MembershipRow {
  id: string; user_id: string; user_email: string; user_full_name: string | null;
  role_id: string; role_name: string; status: string;
}

export function listMemberships(): Promise<MembershipRow[]> {
  return apiFetch<MembershipRow[]>("/memberships");
}

export interface PatchMembershipPayload {
  role_id?: string;
  status?: string;
}

export function patchMembership(id: string, payload: PatchMembershipPayload): Promise<MembershipRow> {
  return apiFetch<MembershipRow>(`/memberships/${id}`, { method: "PATCH", json: payload });
}
