// POST /api/network/levels and /api/network/edge (#158): the network in a box coloured by the
// level a train reaches on each edge, and one edge's findings. Shapes as agreed with the planner
// lane; switch to the generated types in types.ts once #158 is on main.
import { api } from './client';
import type { Finding, Level, Train } from './types';

export interface LevelsRequest { env?: string; date?: string; bbox: [number, number, number, number]; train: Train; zoom?: number }
export interface EdgeProps {
  /** Edge IRI */
  id: string;
  /** Track IRI, or null when the edge has no track to check */
  track: string | null;
  /** Null when the edge has no track: the level is unknown */
  level: Level | null;
  network: 'micro' | 'sol';
  label: string | null;
}
export interface LevelsResponse extends GeoJSON.FeatureCollection<GeoJSON.Geometry, EdgeProps> {
  /** More edges in the box than the planner sends: zoom in. */
  truncated: boolean;
  /** Edges per level in the answer; key "null" or "unknown" for edges without a level. */
  levels: Record<string, number>;
}
export interface EdgeRequest { env?: string; date?: string; id: string; train: Train }
export interface EdgeResponse { id: string; track?: string | null; level: Level | null; label?: string | null; network?: string; findings: Finding[] }

export const networkLevels = (req: LevelsRequest) => api.networkLevels(req as unknown as Record<string, unknown>) as Promise<LevelsResponse>;
export const networkEdge = (req: EdgeRequest) => api.networkEdge(req as unknown as Record<string, unknown>) as Promise<EdgeResponse>;
