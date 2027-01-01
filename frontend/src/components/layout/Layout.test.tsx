import { fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, Link, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MetaContext } from "../../hooks/metaContext";
import { Layout } from "./Layout";

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
});

describe("Layout", () => {
  it("moves the focus to the new page after a navigation, not on the first load", async () => {
    const router = createMemoryRouter([
      {
        element: <Layout />,
        children: [
          { index: true, element: <Link to="/next">Go on</Link> },
          { path: "next", element: <p>The next page</p> },
        ],
      },
    ]);
    render(
      <MetaContext.Provider value={{ meta: null, error: null, wakingUp: false, retry: () => undefined }}>
        <RouterProvider router={router} />
      </MetaContext.Provider>,
    );
    expect(document.body).toHaveFocus();

    fireEvent.click(screen.getByRole("link", { name: "Go on" }));
    await screen.findByText("The next page");
    expect(screen.getByRole("main")).toHaveFocus();
  });
});
