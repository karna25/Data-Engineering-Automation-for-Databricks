import type { ReactNode } from "react";
import { label, type Tone } from "../status";

export function Pill({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return <span className={`pill pill-${tone}`} title={title}>{children}</span>;
}

export function StatePill({ state, tone }: { state: string; tone: Tone }) {
  return <Pill tone={tone}>{label(state)}</Pill>;
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className ?? ""}`}>
      {(title || actions) && (
        <header className="card-head">
          {title && <h2>{title}</h2>}
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Hash({ value, n = 10 }: { value: string | null | undefined; n?: number }) {
  if (!value) return <span className="muted">none</span>;
  return <code title={value}>{value.slice(0, n)}…</code>;
}

export function Time({ at, full }: { at: string | null | undefined; full?: boolean }) {
  if (!at) return <span className="muted">none</span>;
  const d = new Date(at);
  return <time dateTime={at} title={d.toLocaleString()}>{full ? d.toLocaleString() : d.toLocaleTimeString()}</time>;
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return <p className="error" role="alert">{message}</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}
