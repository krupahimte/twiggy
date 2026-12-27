const RECONNECT_MS = 3_000;

type Listeners = Record<string, (event: MessageEvent<string>) => void>;

/**
 * Follows live updates until the returned function is called.
 *
 * Browsers come back by themselves after a lost connection, but give up after an error page. Then
 * this connects again, and tells `onLost` first.
 */
export function follow(url: string, listeners: Listeners, onLost?: () => void): () => void {
  let events: EventSource;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const connect = () => {
    events = new EventSource(url);
    for (const [name, listener] of Object.entries(listeners)) {
      events.addEventListener(name, listener);
    }
    events.addEventListener("error", () => {
      if (events.readyState !== EventSource.CLOSED) return;
      onLost?.();
      timer = setTimeout(connect, RECONNECT_MS);
    });
  };
  connect();
  return () => {
    clearTimeout(timer);
    events.close();
  };
}
