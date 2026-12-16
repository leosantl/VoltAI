// frontend/app/reports/page.tsx
"use client";
import { ReportViewer } from "../../components/ReportViewer";

export default function ReportsPage() {
  return (
    <main>
      <h1>Relatórios executivos</h1>
      <ReportViewer reportType="executive" />
    </main>
  );
}
