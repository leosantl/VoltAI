// frontend/app/reports/technical/page.tsx
"use client";
import { ReportViewer } from "../../../components/ReportViewer";

export default function TechnicalReportPage() {
  return (
    <main>
      <h1>Relatório técnico e de auditoria</h1>
      <ReportViewer reportType="technical" />
    </main>
  );
}
