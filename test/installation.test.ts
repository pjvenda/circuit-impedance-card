import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { subscribe, type Connection, type Update } from "../src/installation";
import { readLive } from "../src/live";
import { buildTree, islandResults } from "../src/model";
import { readVoltages } from "../src/voltage";
import type { CardConfig, NodeConfig, TreeNode } from "../src/types";
import data from "./installations/card.json";

interface Example {
  config: Omit<CardConfig, "type">;
  zs: Record<string, { value: number; guess: boolean; missing: number }>;
}
const examples = data as unknown as Record<string, Example>;

const flat = (node: TreeNode): TreeNode[] => [
  node,
  ...[...node.children, ...node.sources].flatMap(flat),
];
const tree = (nodes: NodeConfig[], supply: CardConfig["supply"] = { ze: 0.35 }) => {
  const root = buildTree({ type: "x", supply, nodes }, true);
  return new Map(flat(root).map((node) => [node.id, node]));
};
const cable = { live: 2.5, cpc: 1.5, length: 20 };
const protection = { type: "B", rating: 32 } as const;

describe("installations from the integration", () => {
  it.each(Object.entries(examples))("%s gives the Zs the integration does", (name, example) => {
    const nodes = flat(buildTree({ type: "x", ...example.config }, true));
    // Without a grid there is no Zs from it.
    expect(Object.keys(example.zs).length > 0).toBe(name !== "off-grid");
    for (const [id, expected] of Object.entries(example.zs)) {
      const node = nodes.find((n) => n.id === id)!;
      expect(node.zsHot, id).toBeCloseTo(expected.value, 3);
      expect(node.guesses.length > 0, id).toBe(expected.guess);
      expect(node.missing.length, id).toBe(expected.missing);
    }
  });

  it("does not compare a Zs that rests on a guess", () => {
    const nodes = tree([
      { id: "a", cable, protection, guess: "assumed length" },
      { id: "b", parent: "a", cable },
    ]);
    expect(nodes.get("b")).toMatchObject({ status: "none", ratio: undefined });
    expect(nodes.get("b")!.guesses).toHaveLength(1);
    expect(nodes.get("b")!.limit).toBeDefined();
  });

  it("compares a Zs with parts left out only once it is too high", () => {
    const at = (length: number) =>
      tree([
        { id: "a", missing: true },
        { id: "b", parent: "a", protection, cable: { ...cable, length } },
      ]).get("b")!;
    expect(at(20).status).toBe("none");
    expect(at(200).ratio).toBeGreaterThan(1);
  });

  it("treats a circuit without cable data as unknown in a card's own options too", () => {
    const supply = { ze: 0.35 };
    const nodes = [
      { id: "cu" },
      { id: "a", parent: "cu", protection },
      { id: "b", parent: "a", cable },
      { id: "c", parent: "cu", r1_r2: 0 },
    ];
    const all = new Map(flat(buildTree({ type: "x", supply, nodes })).map((n) => [n.id, n]));
    // The supply's `ze` includes the cable to the consumer unit unless it is given
    expect(all.get("cu")!.isMissing).toBe(false);
    expect(all.get("a")).toMatchObject({ isMissing: true, status: "none", linkLoop: undefined });
    expect(all.get("b")!.missing).toEqual(["a"]);
    expect(all.get("c")).toMatchObject({ isMissing: false, missing: [] });
  });

  it("does not compare a voltage drop that rests on a guessed cable", () => {
    const w = (state: string, unit = "W") => ({ state, attributes: { unit_of_measurement: unit } });
    const states = { "sensor.a": w("2300"), "sensor.v": w("230", "V"), "sensor.b": w("228", "V") };
    const config: CardConfig = {
      type: "x",
      supply: { ze: 0.35 },
      nodes: [
        { id: "cu", voltage: "sensor.v" },
        { id: "a", parent: "cu", power: "sensor.a", cable, guess: "taken as a radial" },
        { id: "b", parent: "cu", power: "sensor.a", voltage: "sensor.b", cable, guess: "same" },
      ],
    };
    const root = buildTree(config, true);
    const at = readVoltages(root, config, readLive(root, config, states, 0)).nodes;
    expect(at.get("a")).toMatchObject({ isGuess: true, isDropGuess: true, status: "none" });
    // Named in the details panel, because the "?" is for impedance only
    expect(at.get("a")).toMatchObject({ dropGuesses: ["a"], estimateGuesses: ["a"] });
    expect(at.get("a")!.drop).toBeGreaterThan(0);
    // Between two readings, the cable does not matter
    expect(at.get("b")).toMatchObject({ isGuess: false, isDropGuess: false, status: "ok" });
    // Its reading is certain, but the estimate it is compared with is not
    expect(at.get("b")).toMatchObject({ dropGuesses: [], estimateGuesses: ["b"] });
  });

  it("does not compare anything without Ze, except a measured Zs", () => {
    const nodes = tree(
      [
        { id: "a", cable, protection },
        { id: "b", cable, protection, measured: { zs: 0.5 } },
      ],
      {},
    );
    expect(nodes.get("a")!.ratio).toBeUndefined();
    expect(nodes.get("b")!.ratio).toBeGreaterThan(0);
  });

  it("requires Ze in a card's own options", () => {
    expect(() => buildTree({ type: "x", supply: {}, nodes: [{ id: "a" }] })).toThrow("supply.ze");
  });

  it("does not pass protection on where the integration says there is none", () => {
    const nodes = tree([
      { id: "a", protection },
      { id: "b", parent: "a", protection: null },
      { id: "c", parent: "b" },
    ]);
    expect(nodes.get("c")!.limit).toBeUndefined();
  });

  it("accepts a rating without a type, which gives no limit", () => {
    const node = tree([{ id: "a", protection: { rating: 32 } }]).get("a")!;
    expect(node).toMatchObject({ limit: undefined, rating: 32, protectionLabel: "32 A" });
  });

  it("marks a total as partial if the node has loads of its own", () => {
    const states = { "sensor.b": { state: "100", attributes: { unit_of_measurement: "W" } } };
    const flowOf = (own_load?: boolean) => {
      const config: CardConfig = {
        type: "x",
        supply: { ze: 0.35 },
        nodes: [
          { id: "a", own_load },
          { id: "b", parent: "a", power: "sensor.b" },
        ],
      };
      return readLive(buildTree(config, true), config, states as never, 0).nodes.get("a")!;
    };
    expect(flowOf(true).partial).toBe(true);
    expect(flowOf().partial).toBeFalsy();
  });

  it("uses the backup source where there is no grid", () => {
    const config: CardConfig = {
      type: "x",
      supply: { off_grid: true },
      sources: [{ id: "bat", type: "battery", connects_to: "a", backup: "all", ze_unknown: true }],
      nodes: [{ id: "a", missing: true }, { id: "b", parent: "a", cable, guess: "assumed" }],
    } as CardConfig;
    const root = buildTree(config, true);
    expect(readLive(root, config, {}, 0).gridOff).toBe(true);
    expect(islandResults(root).get("b")).toMatchObject({ isGuess: true, missing: ["bat"] });
  });
});

describe("subscription", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("passes on updates, and says when there is nothing to show", async () => {
    let send!: (message: never) => void;
    const stop = vi.fn();
    const connection: Connection = {
      subscribeMessage: vi.fn(async (callback) => ((send = callback as never), stop)),
    };
    const updates: Update[] = [];
    const end = subscribe(connection, undefined, (u) => updates.push(u));
    await vi.advanceTimersByTimeAsync(0);
    expect(connection.subscribeMessage).toHaveBeenCalledWith(expect.anything(), {
      type: "circuit_impedance/subscribe",
    });
    send({ config: { supply: {}, nodes: [] } } as never);
    send({ config: null } as never);
    send({ removed: true } as never);
    expect(updates[0]!.config).toBeDefined();
    expect(updates[1]!.message).toContain("No circuits");
    expect(updates[2]!.message).toContain("removed");
    end();
    expect(stop).toHaveBeenCalled();
    send({ removed: true } as never);
    expect(updates).toHaveLength(3);
  });

  it("tries again after a failure, until stopped", async () => {
    const connection: Connection = {
      subscribeMessage: vi.fn(async () => {
        throw { code: "unknown_command", message: "Unknown command." };
      }),
    };
    const updates: Update[] = [];
    const end = subscribe(connection, "abc", (u) => updates.push(u));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(connection.subscribeMessage).toHaveBeenCalledTimes(2);
    expect(updates[0]!.message).toContain("not running");
    end();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(connection.subscribeMessage).toHaveBeenCalledTimes(2);
  });
});
