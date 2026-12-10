import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SOURCE_CODE_URL } from "../domain/publicSite";
import { SourceCodeLink } from "./SourceCodeLink";

describe("SourceCodeLink", () => {
  it("opens the repository in a new tab without leaking the opener", () => {
    render(<SourceCodeLink />);
    const link = screen.getByRole("link", { name: "Source code" });
    expect(link).toHaveAttribute("href", SOURCE_CODE_URL);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });
});
