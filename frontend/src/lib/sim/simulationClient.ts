/**
 * Simulation client: WebSocket state stream (with reconnect) + REST commands,
 * feeding one shared store. This module is the single source of truth for robot,
 * pedestrian, route and destination state on the frontend; the 3D scene and the
 * 2D minimap both read from it.
 */

import { ApiError, apiClient, websocketUrl } from "@/lib/api/client";
import { SnapshotBuffer } from "@/lib/sim/interpolation";
import { createStore } from "@/lib/sim/store";
import type { DeliveryPriority, HelloMessage, SimulationInfo, SimulationSnapshot } from "@/types/simulation";

export interface ScenarioSummary {
  id: string;
  name: string;
  category: string;
  description: string;
  goal_room_id: string;
  walkers: number;
  ambient_pedestrians: number;
  obstacles: number;
  events: number;
  highlights: string[];
}

export type ConnectionState = "connecting" | "open" | "reconnecting" | "closed";

export interface SimulationState {
  connection: ConnectionState;
  info: SimulationInfo | null;
  snapshot: SimulationSnapshot | null;
  /** last command error shown to the user */
  notice: { level: "info" | "error"; message: string; at: number } | null;
  busy: boolean;
}

export const simulationStore = createStore<SimulationState>({
  connection: "connecting",
  info: null,
  snapshot: null,
  notice: null,
  busy: false,
});

/** Buffer used by the render loop for interpolation (outside React state). */
export const snapshotBuffer = new SnapshotBuffer();

const SIM = "/api/simulation";

export function parseMessage(raw: string): SimulationSnapshot | HelloMessage | null {
  try {
    const message = JSON.parse(raw) as { type?: string };
    if (message.type === "snapshot" || message.type === "hello") {
      return message as SimulationSnapshot | HelloMessage;
    }
  } catch {
    /* ignore malformed frames */
  }
  return null;
}

export class SimulationSocket {
  private socket: WebSocket | null = null;
  private retry = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private keepAlive: ReturnType<typeof setInterval> | null = null;
  private closedByUser = false;
  private lastUiPush = 0;

  constructor(private readonly url = websocketUrl("/ws/simulation")) {}

  connect(): void {
    this.closedByUser = false;
    simulationStore.set({ connection: this.retry ? "reconnecting" : "connecting" });
    const socket = new WebSocket(this.url);
    this.socket = socket;
    socket.onopen = () => {
      this.retry = 0;
      simulationStore.set({ connection: "open" });
      this.keepAlive = setInterval(() => socket.readyState === WebSocket.OPEN && socket.send("ping"), 15000);
    };
    socket.onmessage = (event) => this.handle(String(event.data));
    socket.onclose = () => this.scheduleReconnect();
    socket.onerror = () => socket.close();
  }

  private handle(raw: string): void {
    const message = parseMessage(raw);
    if (!message) return;
    if (message.type === "hello") {
      simulationStore.set({ info: message.info });
      return;
    }
    const now = performance.now();
    snapshotBuffer.push(message, now);
    // React panels only need ~10 updates per second
    if (now - this.lastUiPush > 90) {
      this.lastUiPush = now;
      simulationStore.set({ snapshot: message });
    }
  }

  private scheduleReconnect(): void {
    if (this.keepAlive) clearInterval(this.keepAlive);
    this.keepAlive = null;
    if (this.closedByUser) {
      simulationStore.set({ connection: "closed" });
      return;
    }
    this.retry += 1;
    simulationStore.set({ connection: "reconnecting" });
    const delay = Math.min(5000, 500 * 2 ** Math.min(this.retry, 4));
    this.timer = setTimeout(() => this.connect(), delay);
  }

  close(): void {
    this.closedByUser = true;
    if (this.timer) clearTimeout(this.timer);
    if (this.keepAlive) clearInterval(this.keepAlive);
    this.socket?.close();
    this.socket = null;
  }
}

// ------------------------------------------------------------------ commands
async function command(run: () => Promise<SimulationSnapshot>, success?: string): Promise<boolean> {
  simulationStore.set({ busy: true });
  try {
    const snapshot = await run();
    snapshotBuffer.push(snapshot, performance.now());
    simulationStore.set({
      snapshot,
      busy: false,
      notice: success ? { level: "info", message: success, at: Date.now() } : null,
    });
    return true;
  } catch (error) {
    const message = error instanceof ApiError ? error.message : String(error);
    simulationStore.set({ busy: false, notice: { level: "error", message, at: Date.now() } });
    return false;
  }
}

export const simulationCommands = {
  fetchInfo: () => apiClient.request<SimulationInfo>(`${SIM}/info`),
  setDestination: (roomId: string, priority: DeliveryPriority = "normal") =>
    command(() => apiClient.post<SimulationSnapshot>(`${SIM}/destination`, { room_id: roomId, priority })),
  queueDelivery: (roomId: string, priority: DeliveryPriority) =>
    command(() => apiClient.post<SimulationSnapshot>(`/api/decision/deliveries`, { room_id: roomId, priority }),
      `Queued ${priority} delivery`),
  setStrategy: async (strategy: "fuzzy" | "weighted") => {
    try {
      await apiClient.put(`/api/decision/config`, { strategy });
      simulationStore.set({ notice: { level: "info", message: `Decision strategy: ${strategy}`, at: Date.now() } });
    } catch (error) {
      simulationStore.set({ notice: { level: "error", message: String(error), at: Date.now() } });
    }
  },
  start: () => command(() => apiClient.post<SimulationSnapshot>(`${SIM}/mission/start`, {})),
  pause: () => command(() => apiClient.post<SimulationSnapshot>(`${SIM}/mission/pause`, {})),
  resume: () => command(() => apiClient.post<SimulationSnapshot>(`${SIM}/mission/resume`, {})),
  cancel: () => command(() => apiClient.post<SimulationSnapshot>(`${SIM}/mission/cancel`, {})),
  returnHome: () => command(() => apiClient.post<SimulationSnapshot>(`${SIM}/return-home`, {}), "Returning to the pharmacy"),
  reset: () => command(() => apiClient.post<SimulationSnapshot>(`${SIM}/reset`, {}), "Simulation reset"),
  settings: (body: { pedestrian_count?: number; time_scale?: number; max_speed?: number; running?: boolean }) =>
    command(() => apiClient.put<SimulationSnapshot>(`${SIM}/settings`, body)),
  listScenarios: () => apiClient.request<ScenarioSummary[]>(`/api/scenarios`),
  loadScenario: (id: string, params: Record<string, unknown> = {}) =>
    command(() => apiClient.post<SimulationSnapshot>(`/api/scenarios/${id}/load`, params), "Scenario loaded"),
  clearScenario: () => command(() => apiClient.post<SimulationSnapshot>(`/api/scenarios/clear`, {}), "Free delivery mode"),
  startScenario: () => command(() => apiClient.post<SimulationSnapshot>(`/api/scenarios/start`, {})),
  resetScenario: () => command(() => apiClient.post<SimulationSnapshot>(`/api/scenarios/reset`, {})),
  randomiseObstacles: () =>
    command(() => apiClient.post<SimulationSnapshot>(`/api/scenarios/obstacles/randomise`, {}), "Obstacles moved"),
  setAlgorithms: (body: { local_planner?: string; global_planner?: string; predictor?: string }) =>
    command(() => apiClient.put<SimulationSnapshot>(`/api/scenarios/params`, body), "Algorithm updated"),
};
