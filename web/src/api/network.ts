// POST /api/network/levels and /api/network/edge (#158): the network in a box coloured by the
// level a train reaches on each edge, and one edge's findings. Levels mirror NetworkLevels of
// PR 209; switch to the generated types in types.ts once it is on main.
import { api } from './client';
import type { Finding, Level, Train } from './types';

export interface LevelsRequest { env?: string; date?: string; bbox: [number, number, number, number]; train: Train; limit?: number }
export interface EdgeProps {
  /** Track IRI, or null when the edge has no track to check */
  track: string | null;
  /** Null when the edge has no track: the level is unknown */
  level: Level | null;
  network: 'micro' | 'sol';
}
/** An edge, its IRI as the feature's id. Worst level first. */
export type EdgeFeature = GeoJSON.Feature<GeoJSON.Geometry, EdgeProps> & { id: string };
export interface LevelsResponse extends GeoJSON.FeatureCollection<GeoJSON.Geometry, EdgeProps> {
  features: EdgeFeature[];
  env?: string;
  date?: string;
  /** More edges in the box than `limit`: zoom in. */
  truncated: boolean;
  /** Edges per level A to E, and `none` for edges without a track. */
  levels: Record<string, number>;
}
export interface EdgeRequest { env?: string; date?: string; id: string; train: Train }
export interface EdgeResponse { id: string; track?: string | null; level: Level | null; label?: string | null; network?: string; findings: Finding[] }

export const networkLevels = (req: LevelsRequest) => api.networkLevels(req as unknown as Record<string, unknown>) as Promise<LevelsResponse>;
export const networkEdge = (req: EdgeRequest) => api.networkEdge(req as unknown as Record<string, unknown>) as Promise<EdgeResponse>;
