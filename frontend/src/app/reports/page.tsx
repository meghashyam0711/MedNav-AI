"use client";

import { useEffect, useState } from "react";

import { Card, PageShell } from "@/components/AppNav";
import { analyticsApi } from "@/lib/api/analytics";
import { API_BASE_URL } from "@/lib/api/client";

export default function ReportsPage() {
  const [markdown, setMarkdown] = useState<string>("");
  useEffect(() => {
    fetch(`${API_BASE_URL}${analyticsApi.reportUrl("md")}`).then((r) => r.text()).then(setMarkdown).catch(() => setMarkdown("Backend not reachable."));
  }, []);
  return (
    <PageShell title="Reports" subtitle="Export the recorded evaluation results. Reports are generated from the same sources as the Analytics page.">
      <Card title="Export">
        <div className="flex flex-wrap gap-2">
          {(["md", "json", "csv"] as const).map((f) => (
            <a key={f} href={`${API_BASE_URL}${analyticsApi.reportUrl(f)}`} className="rounded-md border border-mn-stone bg-white px-3 py-1.5 text-[12.5px] text-mn-charcoal hover:border-mn-sage">
              {f === "md" ? "Markdown report" : f === "json" ? "Full JSON" : "Runs (CSV)"}
            </a>
          ))}
        </div>
      </Card>
      <Card title="Preview">
        <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap text-[12px] leading-relaxed text-mn-charcoal/85">{markdown || "Loading…"}</pre>
      </Card>
    </PageShell>
  );
}
