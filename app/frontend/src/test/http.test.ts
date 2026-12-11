import { describe, expect, it, vi } from "vitest";
import { createApi } from "../api";
import { ApiError, HttpApi } from "../api/http";
import { MockApi } from "../api/mock";
import type { RunEvent } from "../types";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

class StubStream {
  readyState = 1;
  onerror: ((e: Event) => void) | null = null;
  onopen: ((e: Event) => void) | null = null;
  closed = false;
  listeners = new Map<string, ((e: MessageEvent) => void)[]>();
  constructor(readonly url: string) {}
  addEventListener(t: string, fn: EventListenerOrEventListenerObject) {
    this.listeners.set(t, [...(this.listeners.get(t) ?? []), fn as (e: MessageEvent) => void]);
  }
  close() { this.closed = true; }
  emit(t: string, data: unknown) { this.listeners.get(t)?.forEach((fn) => fn(new MessageEvent(t, { data: JSON.stringify(data) }))); }
}

const ev = (seq: number): RunEvent => ({ seq, run_id: "r1", at: "2026-01-01T00:00:00+00:00", kind: "run_status", object_id: null, payload: {}, synthetic: false, provenance: "local" });

describe("HttpApi", () => {
  it("chooses the backend by default and the mock only when asked", () => {
    expect(createApi(undefined).mode).toBe("http");
    expect(createApi("mock")).toBeInstanceOf(MockApi);
  });

  it("turns a structured backend error into an actionable message", async () => {
    const api = new HttpApi("", async () => json(409, { detail: { code: "approval_expired", message: "the approval has expired" } }));
    const err = await api.start("r1").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("approval_expired");
    expect(err.message).toMatch(/approve it again/);
  });

  it("reports an unreachable backend plainly", async () => {
    const api = new HttpApi("", async () => { throw new TypeError("fetch failed"); });
    await expect(api.health()).rejects.toMatchObject({ code: "network" });
  });

  it("posts typed bodies to the documented paths", async () => {
    const fetchFn = vi.fn(async () => json(200, {}));
    const api = new HttpApi("", fetchFn as unknown as typeof fetch);
    await api.approve("r 1", { approved_by: "me", acknowledge_caps: true, object_ids: ["O01", "O02"] });
    await api.humanDecision("r1", "O02", "accept_finding", "ok");
    await api.testEvent("r1", { kind: "scope_change", object_ids: ["O01"] });
    const calls = fetchFn.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map((c) => c[0])).toEqual(["/api/runs/r%201/approve", "/api/runs/r1/objects/O02/decision", "/api/runs/r1/test-events"]);
    expect(JSON.parse(String(calls[0][1].body))).toMatchObject({ object_ids: ["O01", "O02"] });
  });

  it("streams events once each, reports reconnects and stops at the end", () => {
    let stream: StubStream | null = null;
    const api = new HttpApi("", fetch, (url) => (stream = new StubStream(url)) as unknown as EventSource);
    const got: number[] = [];
    const states: string[] = [];
    api.subscribe("r1", 3, (e) => got.push(e.seq), { onConnection: (s) => states.push(s) });
    const s = stream as unknown as StubStream;
    expect(s.url).toBe("/api/runs/r1/stream?after=3");
    s.emit("run_event", ev(4));
    s.onerror?.(new Event("error"));
    s.emit("run_event", ev(4)); // replayed after the reconnect
    s.emit("run_event", ev(5));
    s.emit("end", { status: "cancelled" });
    expect(got).toEqual([4, 5]);
    expect(states).toEqual(["reconnecting", "closed"]);
    expect(s.closed).toBe(true);
  });
});
