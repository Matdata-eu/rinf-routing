// POST /api/journeys/compare (#160, PR 166): up to five trains on one journey. The shapes mirror
// the planner's CompareResponse; switch to the generated ones in types.ts once PR 166 is on main.
import { api } from './client';
import type { JourneyRequest, Level, Plan, RuleResult } from './types';

export interface CompareTrain { train: string; level: Level | null; plan?: Plan | null; diagnosis_available?: boolean }
export interface CompareRule { rule: string; key: string; results: Record<string, RuleResult> }
export interface CompareResponse { request_id: string; trains: CompareTrain[]; rules: CompareRule[]; timings_ms?: Record<string, number> }

export const compareTrains = (req: JourneyRequest) => api.compare(req) as Promise<CompareResponse>;
