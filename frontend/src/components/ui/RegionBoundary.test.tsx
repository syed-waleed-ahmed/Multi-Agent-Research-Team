import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RegionBoundary } from "./RegionBoundary";

describe("RegionBoundary", () => {
  it("keeps the rest of the page when one region crashes, and can show it again", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    let broken = true;
    const Region = () => {
      if (broken) throw new Error("boom");
      return <p>The sources</p>;
    };
    render(
      <>
        <p>The report</p>
        <RegionBoundary name="sources">
          <Region />
        </RegionBoundary>
      </>,
    );
    expect(screen.getByText("The report")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("The sources could not be shown");

    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByText("The sources")).toBeInTheDocument();
  });
});
