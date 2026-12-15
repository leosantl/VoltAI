// frontend/components/RecommendationsBoard.tsx
"use client";
import { useEffect, useState } from "react";
import {
  listRecommendations, approveRecommendation, rejectRecommendation, Recommendation,
} from "../lib/recommendations";

export function RecommendationsBoard() {
  const [recommendations, setRecommendations] = useState<Recommendation[] | null>(null);

  async function refresh() {
    const result = await listRecommendations();
    setRecommendations(result.is_empty ? [] : result.recommendations);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleApprove(id: string) {
    const updated = await approveRecommendation(id);
    setRecommendations((current) =>
      (current ?? []).map((r) => (r.id === id ? updated : r)));
  }

  async function handleReject(id: string) {
    const updated = await rejectRecommendation(id);
    setRecommendations((current) =>
      (current ?? []).map((r) => (r.id === id ? updated : r)));
  }

  if (recommendations === null) return <p>Carregando...</p>;
  if (recommendations.length === 0) return <p>Nenhuma recomendação disponível ainda.</p>;

  return (
    <table>
      <thead>
        <tr>
          <th>Título</th><th>Prioridade</th><th>Economia estimada</th><th>Status</th><th>Ações</th>
        </tr>
      </thead>
      <tbody>
        {recommendations.map((r) => (
          <tr key={r.id}>
            <td>{r.title}</td>
            <td>{r.priority_score}</td>
            <td>R$ {r.estimated_savings_amount}</td>
            <td>{r.status}</td>
            <td>
              <button type="button" disabled={r.status !== "proposed"}
                      onClick={() => handleApprove(r.id)}>
                Aprovar
              </button>
              <button type="button" disabled={r.status !== "proposed"}
                      onClick={() => handleReject(r.id)}>
                Rejeitar
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
