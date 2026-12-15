// frontend/components/ActionPlanTracker.tsx
"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  listActionPlans, startActionPlan, completeActionPlan, cancelActionPlan, ActionPlan,
} from "../lib/action-plans";

type Transition = { label: string; next: "start" | "complete" | "cancel" };

// Mirrors the backend's legal-transition table (app/analytics/action_plan_lifecycle.py):
// planned -> in_progress|cancelled; in_progress -> completed|cancelled;
// overdue -> in_progress|completed|cancelled; completed/cancelled are terminal.
function legalNextActions(status: string): Transition[] {
  if (status === "planned") {
    return [{ label: "Iniciar", next: "start" }, { label: "Cancelar", next: "cancel" }];
  }
  if (status === "in_progress") {
    return [{ label: "Concluir", next: "complete" }, { label: "Cancelar", next: "cancel" }];
  }
  if (status === "overdue") {
    return [
      { label: "Iniciar", next: "start" },
      { label: "Concluir", next: "complete" },
      { label: "Cancelar", next: "cancel" },
    ];
  }
  return [];
}

export function ActionPlanTracker() {
  const [plans, setPlans] = useState<ActionPlan[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    const result = await listActionPlans();
    setPlans(result.is_empty ? [] : result.action_plans);
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleTransition(id: string, next: "start" | "complete" | "cancel") {
    setError(null);
    const action = next === "start" ? startActionPlan
      : next === "complete" ? completeActionPlan : cancelActionPlan;
    try {
      const updated = await action(id);
      setPlans((current) => (current ?? []).map((p) => (p.id === id ? updated : p)));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (plans === null) return <p>Carregando...</p>;
  if (plans.length === 0) return <p>Nenhum plano de ação disponível ainda.</p>;

  return (
    <div>
      {error && <p role="alert">{error}</p>}
      <table>
        <thead>
          <tr>
            <th>Título</th><th>Prazo</th><th>Status</th><th>Ações</th>
            <th>Comparação antes/depois</th><th>Medição e verificação</th>
          </tr>
        </thead>
        <tbody>
          {plans.map((p) => (
            <tr key={p.id}>
              <td>{p.title}</td>
              <td>
                {p.due_date}
                {p.status === "overdue" && <span> (atrasado)</span>}
              </td>
              <td>{p.status}</td>
              <td>
                {legalNextActions(p.status).map(({ label, next }) => (
                  <button key={next} type="button" onClick={() => handleTransition(p.id, next)}>
                    {label}
                  </button>
                ))}
              </td>
              <td>
                {p.intervention_comparison ? (
                  <span>
                    {p.intervention_comparison.label}: {p.intervention_comparison.change_pct ?? "n/d"}%
                  </span>
                ) : p.has_intervention_comparison ? (
                  <span>Sem dados suficientes para comparação</span>
                ) : (
                  <span>Disponível após conclusão</span>
                )}
              </td>
              <td>
                {p.status === "completed" ? (
                  <Link href={`/action-plans/${p.id}/measurement`}>Medição e verificação</Link>
                ) : (
                  <span>Disponível após conclusão</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
