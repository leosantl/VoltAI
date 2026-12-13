// frontend/app/meters/new/page.tsx
"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { MeterForm } from "../../../components/MeterForm";

export default function NewMeterPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const siteId = searchParams.get("site_id") ?? "";

  return (
    <main>
      <h1>Novo medidor</h1>
      <MeterForm siteId={siteId} onCreated={() => router.push("/meters")} />
    </main>
  );
}
