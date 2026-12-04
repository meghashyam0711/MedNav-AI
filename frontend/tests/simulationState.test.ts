import { afterEach, describe, expect, it, vi } from "vitest";

import { SnapshotBuffer, interpolatePedestrians, interpolateRobot } from "@/lib/sim/interpolation";
import { parseMessage, simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { createStore } from "@/lib/sim/store";
import type { SimulationSnapshot } from "@/types/simulation";

function snapshot(tick: number, x: number, people: { id: string; x: number }[] = []): SimulationSnapshot {
  return {
    type: "snapshot",
    tick,
    time_s: tick / 20,
    layout_id: "general_hospital",
    running: true,
    time_scale: 1,
    robot: {
      x, y: 5, heading: 0, speed: 1, angular_speed: 0, target_speed: 1, speed_factor: 1,
      max_speed: 1.1, radius: 0.35, status: "moving", odometer_m: 0,
    },
    pedestrians: people.map((p) => ({
      id: p.id, role: "visitor", x: p.x, y: 2, heading: 0, speed: 1, radius: 0.25, state: "walking", appearance: 1,
    })),
    perception: { source: "simulated_ground_truth", note: "", sensor_range_m: 6, detections: [], nearest_distance_m: null },
    safety: {
      state: "clear", speed_factor: 1, stop_distance_m: 1, slow_distance_m: 2, reason: "", blocking_pedestrian_id: null,
      stopped_for_s: 0, replans: 0,
    },
    mission: {
      status: "executing", destination_room_id: "ward", destination_name: "Ward", route: [], route_version: 1,
      route_length_m: 10, remaining_m: 5, eta_s: 5, progress: 0.5, message: null,
    },
    events: [],
  };
}

describe("SnapshotBuffer interpolation", () => {
  it("renders slightly in the past between the bracketing snapshots", () => {
    const buffer = new SnapshotBuffer(6, 50);
    buffer.push(snapshot(1, 0), 1000);
    buffer.push(snapshot(2, 1), 1050);
    const sample = buffer.sample(1075); // render time 1025 -> halfway
    expect(sample).not.toBeNull();
    expect(interpolateRobot(sample!.a, sample!.b, sample!.t).x).toBeCloseTo(0.5, 6);
  });

  it("clamps to the newest snapshot when data is late", () => {
    const buffer = new SnapshotBuffer(6, 50);
    buffer.push(snapshot(1, 0), 1000);
    buffer.push(snapshot(2, 1), 1050);
    const sample = buffer.sample(5000)!;
    expect(interpolateRobot(sample.a, sample.b, sample.t).x).toBe(1);
  });

  it("drops history when the simulation is reset (tick goes backwards)", () => {
    const buffer = new SnapshotBuffer();
    buffer.push(snapshot(500, 3), 1000);
    buffer.push(snapshot(1, 9), 1050);
    expect(buffer.latest?.tick).toBe(1);
    expect(buffer.sample(2000)!.a.tick).toBe(1);
  });

  it("interpolates people and lets newcomers appear in place", () => {
    const a = snapshot(1, 0, [{ id: "P1", x: 0 }]);
    const b = snapshot(2, 0, [{ id: "P1", x: 2 }, { id: "P2", x: 7 }]);
    const people = interpolatePedestrians(a, b, 0.5);
    expect(people.find((p) => p.id === "P1")!.x).toBe(1);
    expect(people.find((p) => p.id === "P2")!.x).toBe(7);
  });
});

describe("simulation client", () => {
  afterEach(() => vi.restoreAllMocks());

  it("parses snapshot and hello frames and ignores anything else", () => {
    expect(parseMessage(JSON.stringify(snapshot(3, 1)))?.type).toBe("snapshot");
    expect(parseMessage('{"type":"hello","info":{}}')?.type).toBe("hello");
    expect(parseMessage("pong")).toBeNull();
    expect(parseMessage('{"type":"other"}')).toBeNull();
  });

  it("updates the shared store after a successful command", async () => {
    const next = snapshot(9, 4);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(next), { status: 200 })));
    const ok = await simulationCommands.setDestination("ward");
    expect(ok).toBe(true);
    expect(simulationStore.get().snapshot?.tick).toBe(9);
    const [url, init] = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0]!;
    expect(String(url)).toContain("/api/simulation/destination");
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ room_id: "ward", priority: "normal" });
  });

  it("surfaces backend refusals (e.g. restricted rooms) as a notice", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: "restricted_area", message: "'MRI Suite' is a restricted area" }), {
          status: 403,
        }),
      ),
    );
    const ok = await simulationCommands.setDestination("mri");
    expect(ok).toBe(false);
    expect(simulationStore.get().notice).toMatchObject({ level: "error", message: "'MRI Suite' is a restricted area" });
  });
});

describe("store", () => {
  it("merges partial updates and notifies subscribers", () => {
    const store = createStore({ a: 1, b: "x" });
    let calls = 0;
    const unsubscribe = store.subscribe(() => (calls += 1));
    store.set({ a: 2 });
    store.set((s) => ({ b: s.b + "y" }));
    expect(store.get()).toEqual({ a: 2, b: "xy" });
    expect(calls).toBe(2);
    unsubscribe();
    store.set({ a: 3 });
    expect(calls).toBe(2);
  });
});
