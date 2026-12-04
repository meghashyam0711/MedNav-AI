import { apiClient } from "@/lib/api/client";

export interface ErrorMetrics {
  ade_m: number;
  fde_m: number;
  rmse_m: number;
  samples: number;
}

export interface EpisodeSummary {
  episodes: number;
  success_rate: number;
  collision_rate: number;
  mean_time_s: number | null;
  path_efficiency: number | null;
  override_rate: number;
  mean_return: number;
}

export interface RunRecord {
  run_id: number;
  scenario_id: string;
  local_planner: string;
  global_planner: string;
  status: string;
  duration_s: number | null;
  route_length_m: number;
  path_length_m: number;
  collisions: number;
  replans: number;
  min_human_distance_m: number | null;
  safety_overrides: number;
}

export interface BenchmarkRun extends RunRecord {
  decision_latency_ms: number | null;
  ms_per_step: number;
}

export interface BenchmarkState {
  status: string;
  error?: string;
  runs?: BenchmarkRun[];
  global_planners?: { scenario_id: string; algorithm: string; time_ms: number; expanded_nodes: number; path_length_m: number }[];
  wall_time_s?: number;
}

export interface AnalyticsSummary {
  deliveries: {
    runs: number;
    success_rate: number | null;
    mean_time_s: number | null;
    collision_rate: number | null;
    path_efficiency: number | null;
    mean_replans: number | null;
    history: RunRecord[];
  };
  benchmark: BenchmarkState | null;
  decision: { strategy: string; latency_ms_mean: number | null; persisted: Record<string, number> | null; evaluation: Record<string, unknown> | null };
  detection: {
    frames: number;
    precision: number | null;
    recall: number | null;
    mean_iou: number | null;
    latency_ms_mean: number | null;
    latency_ms_p95: number | null;
    true_positives: number;
    false_positives: number;
    false_negatives: number;
  };
  prediction: {
    device: string;
    train_windows: number;
    val_windows: number;
    epochs_run: number;
    train_time_s: number;
    best_val_ade_m: number;
    history: { epoch: number; train_mse: number; val_ade_m: number }[];
    evaluation: Record<string, Record<string, ErrorMetrics>>;
  } | null;
  ppo: {
    training_log: Record<string, number | null>[] | null;
    evaluation: Record<string, Record<string, EpisodeSummary>> | null;
  };
}

export const analyticsApi = {
  summary: () => apiClient.request<AnalyticsSummary>("/api/analytics/summary"),
  reportUrl: (fmt: "json" | "csv" | "md") => `/api/analytics/report?fmt=${fmt}`,
};
