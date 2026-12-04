"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Card, PageShell } from "@/components/AppNav";
import { LOCAL_PLANNERS, PREDICTORS } from "@/components/sim/ui/ControlPanel";
import { type ScenarioSummary, simulationCommands } from "@/lib/sim/simulationClient";

export default function ScenariosPage() {
  const router = useRouter();
  const [list, setList] = useState<ScenarioSummary[]>([]);
  const [planner, setPlanner] = useState("dwa");
  const [predictor, setPredictor] = useState("cv");
  const [people, setPeople] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    simulationCommands.listScenarios().then(setList).catch((e) => setError(String(e)));
  }, []);

  const open = async (id: string) => {
    const params: Record<string, unknown> = { local_planner: planner, predictor };
    if (people !== "") params.pedestrian_count = Number(people);
    if (await simulationCommands.loadScenario(id, params)) router.push("/");
  };

  return (
    <PageShell title="Scenarios" subtitle="Repeatable test situations. Loading one places the robot at its start with the planned route; press Start in the simulation to run it.">
      <Card title="Run settings">
        <div className="flex flex-wrap items-center gap-4 text-[12.5px]">
          <label className="flex items-center gap-2">Local planner
            <select value={planner} onChange={(e) => setPlanner(e.target.value)} className="rounded-md border border-mn-stone bg-white px-2 py-1">
              {LOCAL_PLANNERS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">Prediction
            <select value={predictor} onChange={(e) => setPredictor(e.target.value)} className="rounded-md border border-mn-stone bg-white px-2 py-1">
              {PREDICTORS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">Extra people
            <input type="number" min={0} max={60} placeholder="default" value={people} onChange={(e) => setPeople(e.target.value)} className="w-24 rounded-md border border-mn-stone bg-white px-2 py-1" />
          </label>
        </div>
      </Card>
      {error ? <p className="text-[13px] text-[#8a4630]">{error}</p> : null}
      <div className="grid gap-4 md:grid-cols-2">
        {list.map((s) => (
          <Card key={s.id} title={s.category} actions={<button type="button" onClick={() => open(s.id)} className="rounded-md bg-mn-teal px-3 py-1.5 text-[12px] text-white">Open in simulation</button>}>
            <p className="text-[15px] font-semibold text-mn-charcoal">{s.name}</p>
            <p className="mt-1 text-mn-charcoal/75">{s.description}</p>
            <p className="mt-2 text-[12px] text-mn-charcoal/60">
              Goal {s.goal_room_id} · {s.walkers} scripted walkers · {s.ambient_pedestrians} roaming people · {s.obstacles} obstacles · {s.events} timed events
            </p>
            {s.highlights.length ? (
              <ul className="mt-2 list-disc pl-5 text-[12px] text-mn-charcoal/70">
                {s.highlights.map((h) => <li key={h}>{h}</li>)}
              </ul>
            ) : null}
          </Card>
        ))}
      </div>
    </PageShell>
  );
}
