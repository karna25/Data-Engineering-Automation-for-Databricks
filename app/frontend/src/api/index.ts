import { HttpApi } from "./http";
import { MockApi } from "./mock";
import type { Api } from "./types";

/**
 * The app talks to the local backend by default. `VITE_API_MODE=mock` (set on the command line, never in a .env file)
 * runs the labelled in-browser mock instead, for interface review without a backend.
 */
export function createApi(mode: string | undefined = import.meta.env.VITE_API_MODE): Api {
  return mode === "mock" ? new MockApi() : new HttpApi();
}

export { ApiError, HttpApi } from "./http";
export type { Api, NewRun } from "./types";
