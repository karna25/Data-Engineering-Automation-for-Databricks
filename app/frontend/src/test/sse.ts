/** A small EventSource stand-in over fetch streams, for tests that run outside a browser. */
export class FetchEventSource {
  readyState = 0;
  onerror: ((e: Event) => void) | null = null;
  onopen: ((e: Event) => void) | null = null;
  private listeners = new Map<string, ((e: MessageEvent) => void)[]>();
  private ctrl = new AbortController();

  constructor(url: string, headers: Record<string, string> = {}) {
    void this.run(url, headers);
  }

  addEventListener(type: string, fn: EventListenerOrEventListenerObject) {
    const list = this.listeners.get(type) ?? [];
    list.push(fn as (e: MessageEvent) => void);
    this.listeners.set(type, list);
  }

  close() {
    this.readyState = 2;
    this.ctrl.abort();
  }

  private dispatch(type: string, data: string, id: string) {
    for (const fn of this.listeners.get(type) ?? []) fn(new MessageEvent(type, { data, lastEventId: id }));
  }

  private async run(url: string, headers: Record<string, string>) {
    try {
      const r = await fetch(url, { headers, signal: this.ctrl.signal });
      this.readyState = 1;
      this.onopen?.(new Event("open"));
      const reader = r.body!.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i: number;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i);
          buf = buf.slice(i + 2);
          let type = "message", data = "", id = "";
          for (const line of block.split("\n")) {
            if (line.startsWith("event: ")) type = line.slice(7);
            else if (line.startsWith("data: ")) data += line.slice(6);
            else if (line.startsWith("id: ")) id = line.slice(4);
          }
          if (data) this.dispatch(type, data, id);
        }
      }
    } catch {
      if (this.readyState !== 2) this.onerror?.(new Event("error"));
    }
  }
}
