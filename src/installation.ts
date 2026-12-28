import type { CardConfig } from "./types";
import type { States } from "./live";

/** The parts of Home Assistant's `hass` object that the card uses */
export interface Hass {
  states: States;
  connection?: Connection;
  config?: { components: string[] };
}

export interface Connection {
  subscribeMessage(
    callback: (message: Message) => void,
    request: { type: string; entry?: string },
  ): Promise<() => unknown>;
}

interface Message {
  config?: Omit<CardConfig, "type"> | null;
  removed?: boolean;
}

/** Either the installation, or the reason there is none to show */
export interface Update {
  config?: Omit<CardConfig, "type">;
  message?: string;
}

const RETRY_MS = 10_000;
const WHERE = "Settings > Devices & services > Circuit Impedance";

const failure = (error: { code?: string; message?: string }): string =>
  error?.code === "unknown_command"
    ? "The Circuit Impedance integration is not running. Add it, or list nodes in this card's options."
    : (error?.message ?? "The installation could not be loaded");

/**
 * Follows an installation in the integration, and tries again if that fails,
 * for example while Home Assistant starts. Returns a function that stops it.
 */
export function subscribe(
  connection: Connection,
  entry: string | undefined,
  receive: (update: Update) => void,
): () => void {
  let isStopped = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let unsubscribe: (() => unknown) | undefined;

  const onMessage = ({ config, removed }: Message) => {
    if (isStopped) return;
    if (removed) receive({ message: "This installation was removed." });
    else if (config) receive({ config });
    else receive({ message: `No circuits have been entered yet. Go to ${WHERE} and press the settings button.` });
  };
  const start = async () => {
    try {
      const stop = await connection.subscribeMessage(onMessage, {
        type: "circuit_impedance/subscribe",
        ...(entry === undefined ? {} : { entry }),
      });
      if (isStopped) stop();
      else unsubscribe = stop;
    } catch (error) {
      if (isStopped) return;
      receive({ message: failure(error as { code?: string; message?: string }) });
      retry = setTimeout(start, RETRY_MS);
    }
  };
  void start();
  return () => {
    isStopped = true;
    clearTimeout(retry);
    unsubscribe?.();
  };
}
