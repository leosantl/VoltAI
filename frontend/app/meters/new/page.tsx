// frontend/app/meters/new/page.tsx
"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { MeterForm } from "../../../components/MeterForm";

function NewMeterPageContent() {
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

// useSearchParams() requires a Suspense boundary so Next.js can statically
// prerender this route without bailing out the whole build.
export default function NewMeterPage() {
  return (
    <Suspense>
      <NewMeterPageContent />
    </Suspense>
  );
}
