import type { ReactNode } from "react";

export interface PanelProps {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}

/** Card container used by every dashboard side panel. */
export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = "",
}: PanelProps): React.JSX.Element {
  return (
    <section className={`rounded-xl border border-surface-700 bg-surface-900 p-3 ${className}`}>
      <header className="mb-2.5 flex items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">{title}</h2>
          {subtitle ? <p className="mt-0.5 text-[11px] text-slate-500">{subtitle}</p> : null}
        </div>
        {actions}
      </header>
      {children}
    </section>
  );
}
