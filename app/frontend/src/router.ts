import { useEffect, useState } from "react";

export type Route = { page: "runs" } | { page: "run"; runId: string; objectId?: string };

export function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "runs" && parts[1]) return { page: "run", runId: parts[1], objectId: parts[2] === "objects" ? parts[3] : undefined };
  return { page: "runs" };
}

export function href(route: Route): string {
  if (route.page === "runs") return "#/";
  return route.objectId ? `#/runs/${route.runId}/objects/${route.objectId}` : `#/runs/${route.runId}`;
}

export function navigate(route: Route): void {
  window.location.hash = href(route);
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parse(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}
