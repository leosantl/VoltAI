// frontend/lib/dashboard.ts
import { apiFetch } from "./api";

export interface PeriodPoint {
  period: string;
  consumption_kwh: string | null;
  has_data: boolean;
}

export interface ConsumptionDashboard {
  site_id: string;
  is_empty: boolean;
  current_period: PeriodPoint[];
  previous_period: PeriodPoint[];
}

export interface EquipmentSeries {
  meter_id: string;
  serial_number: string;
  current_period: PeriodPoint[];
  previous_period: PeriodPoint[];
}

export interface EquipmentConsumptionDashboard {
  site_id: string;
  is_empty: boolean;
  equipment: EquipmentSeries[];
}

export interface SiteKpis {
  site_id: string;
  is_empty: boolean;
  total_consumption_kwh: string | null;
  total_cost_amount: string | null;
  kwh_per_m2: string | null;
  kwh_per_occupant: string | null;
  cost_per_kwh: string | null;
}

export interface PortfolioSite {
  id: string;
  name: string;
  type: string;
  total_consumption_kwh: string | null;
  total_cost_amount: string | null;
}

export interface PortfolioRegion {
  id: string | null;
  name: string;
  sites: PortfolioSite[];
}

export interface Portfolio {
  is_empty: boolean;
  regions: PortfolioRegion[];
}

export interface ExecutiveRankedSite {
  rank: number;
  site_id: string;
  site_name: string;
  total_cost_amount: string;
  total_consumption_kwh: string;
  cost_per_kwh: string | null;
}

export interface ExecutiveDashboard {
  is_empty: boolean;
  ranking: ExecutiveRankedSite[];
  total_cost_amount: string | null;
  total_consumption_kwh: string | null;
}

export function getConsumptionDashboard(siteId: string): Promise<ConsumptionDashboard> {
  return apiFetch<ConsumptionDashboard>(`/dashboard/consumption?site_id=${siteId}`);
}

export function getEquipmentConsumptionDashboard(siteId: string): Promise<EquipmentConsumptionDashboard> {
  return apiFetch<EquipmentConsumptionDashboard>(`/dashboard/consumption/equipment?site_id=${siteId}`);
}

export function getSiteKpis(siteId: string): Promise<SiteKpis> {
  return apiFetch<SiteKpis>(`/dashboard/kpis?site_id=${siteId}`);
}

export function getPortfolio(): Promise<Portfolio> {
  return apiFetch<Portfolio>("/dashboard/portfolio");
}

export function getExecutiveDashboard(): Promise<ExecutiveDashboard> {
  return apiFetch<ExecutiveDashboard>("/dashboard/executive");
}
