// frontend/components/ReportViewer.tsx
"use client";
import { useEffect, useState } from "react";
import {
  ExportFormat, ReportLine, ReportType, exportReport, getExecutiveReport, getTechnicalReport,
} from "../lib/reports";

const FORMATS: ExportFormat[] = ["csv", "xlsx", "pdf"];

export function ReportViewer({ reportType }: { reportType: ReportType }) {
  const [lines, setLines] = useState<ReportLine[] | null>(null);
  const [exportedFileId, setExportedFileId] = useState<string | null>(null);

  useEffect(() => {
    const fetcher = reportType === "executive" ? getExecutiveReport : getTechnicalReport;
    fetcher().then((r) => setLines(r.lines));
  }, [reportType]);

  async function handleExport(format: ExportFormat) {
    const result = await exportReport(reportType, format);
    setExportedFileId(result.id);
  }

  return (
    <div>
      {FORMATS.map((format) => (
        <button key={format} type="button" onClick={() => handleExport(format)}>
          {format.toUpperCase()}
        </button>
      ))}
      {exportedFileId && <p>Exportado: arquivo {exportedFileId}</p>}

      {lines === null ? (
        <p>Carregando...</p>
      ) : lines.length === 0 ? (
        <p>Nenhum dado disponível para este período.</p>
      ) : (
        <table>
          <thead><tr><th>Descrição</th><th>Valor</th><th>Unidade</th><th>Origem</th></tr></thead>
          <tbody>
            {lines.map((line, i) => (
              <tr key={i}>
                <td>{line.label}</td><td>{line.value}</td><td>{line.unit}</td>
                <td>{line.source_table}:{line.source_ids.join(";")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
