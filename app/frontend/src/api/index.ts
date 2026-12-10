import { MockApi } from "./mock";
import type { Api } from "./types";

/** Interface-review build: the UI runs on the in-browser mock only. */
export function createApi(): Api {
  return new MockApi();
}

export type { Api, NewRun } from "./types";
