import { describe, expect, it } from "vitest";
import { version } from "../package.json";
import { CARD_VERSION, versionText } from "../src/version";

describe("versions on the page", () => {
  it("shows both, and nothing to do when they belong together", () => {
    expect(CARD_VERSION).toBe(version);
    expect(versionText("0.0.5", "0.0.5")).toEqual({ text: "Card 0.0.5 · Integration 0.0.5" });
    expect(versionText("0.0.5-0ab32c1", "0.0.5").problem).toBeUndefined();
  });

  it("says which of the two is old", () => {
    expect(versionText("0.0.10", "0.0.9").problem).toContain("Reset frontend cache");
    expect(versionText("0.1.0", "0.0.9").problem).toContain("Reset frontend cache");
    expect(versionText("0.0.9", "0.0.10").problem).toContain("Restart Home Assistant");
    expect(versionText("0.0.9-0ab32c1", "0.1.0").problem).toContain("Restart Home Assistant");
    expect(versionText(undefined, "0.0.5")).toMatchObject({
      text: "Card 0.0.5 · Integration before 0.0.5", problem: expect.stringContaining("Restart"),
    });
  });
});
