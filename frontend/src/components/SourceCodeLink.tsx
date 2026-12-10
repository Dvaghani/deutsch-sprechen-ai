import { Code2 } from "lucide-react";

import { SOURCE_CODE_URL } from "../domain/publicSite";

/** Small icon link to the project's source code (required by the AGPL); adds no height. */
export function SourceCodeLink() {
  return (
    <a
      className="icon-btn"
      href={SOURCE_CODE_URL}
      target="_blank"
      rel="noopener noreferrer"
      aria-label="Source code"
      title="Source code (AGPL-3.0)"
    >
      <Code2 size={16} aria-hidden="true" />
    </a>
  );
}
