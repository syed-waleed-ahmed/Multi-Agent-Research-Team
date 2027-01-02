import { describe, expect, it } from "vitest";
import { withoutTitle } from "./report";

describe("withoutTitle", () => {
  it("leaves out a title that repeats the topic", () => {
    expect(withoutTitle("# Tuning ef\\_search\n\n## Summary\nText", "Tuning  ef_search")).toBe("## Summary\nText");
  });

  it("keeps a title that says something else", () => {
    const report = "# Vector databases in 2027\n\nText";
    expect(withoutTitle(report, "Vector databases")).toBe(report);
  });

  it("keeps a report without a title", () => {
    expect(withoutTitle("## Summary\nText", "Summary")).toBe("## Summary\nText");
  });
});
