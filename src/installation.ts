import type { CardConfig } from "./types";
import type { States } from "./live";

/** The parts of Home Assistant's `hass` object that the card uses */
export interface Hass {
  states: States;
  connection?: Connection;
  callWS?<T>(request: { type: string; [key: string]: unknown }): Promise<T>;
  config?: { components: string[] };
  /** Pages of this Home Assistant, by address */
  panels?: Record<string, { url_path: string; config_panel_domain?: string | null }>;
}

export interface Connection {
  subscribeMessage<T>(
    callback: (message: T) => void,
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
export const REMOVED = "This installation was removed.";
const WHERE = "Settings > Devices & services > Circuit Impedance";

const failure = (error: { code?: string; message?: string }): string =>
  error?.code === "unknown_command"
    ? "The Circuit Impedance integration is not running. Add it, or list nodes in this card's options."
    : error?.code === "unauthorized"
      ? "Only administrators can change circuits."
    : (error?.message ?? "The installation could not be loaded");

/**
 * Follows something in the integration, and tries again if that fails, for
 * example while Home Assistant starts. Returns a function that stops it.
 */
export function follow<T>(
  connection: Connection,
  request: { type: string; entry?: string },
  onMessage: (message: T) => void,
  onFailure: (reason: string) => void,
): () => void {
  let isStopped = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let unsubscribe: (() => unknown) | undefined;

  const start = async () => {
    try {
      const stop = await connection.subscribeMessage<T>((message) => {
        if (!isStopped) onMessage(message);
      }, request);
      if (isStopped) stop();
      else unsubscribe = stop;
    } catch (error) {
      if (isStopped) return;
      onFailure(failure(error as { code?: string; message?: string }));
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

/** Follows an installation, as the cards draw it */
export function subscribe(
  connection: Connection,
  entry: string | undefined,
  receive: (update: Update) => void,
): () => void {
  return follow<Message>(
    connection,
    { type: "circuit_impedance/subscribe", ...(entry === undefined ? {} : { entry }) },
    ({ config, removed }) => {
      if (removed) receive({ message: REMOVED });
      else if (config) receive({ config });
      else receive({ message: `No circuits have been entered yet. Edit this card to add some, or go to ${WHERE} and press the Configure button.` });
    },
    (message) => receive({ message }),
  );
}
