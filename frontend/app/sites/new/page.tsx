// frontend/app/sites/new/page.tsx
"use client";
import { useRouter } from "next/navigation";
import { SiteForm } from "../../../components/SiteForm";

export default function NewSitePage() {
  const router = useRouter();
  return (
    <main>
      <h1>Nova unidade</h1>
      <SiteForm onCreated={(site) => router.push(`/sites/${site.id}`)} />
    </main>
  );
}
