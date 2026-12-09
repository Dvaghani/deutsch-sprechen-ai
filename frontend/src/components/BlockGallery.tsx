import { useState } from "react";

import { BLOCK_GALLERY_ENTRIES } from "../fixtures/blockGalleryFixture";
import { BlockRenderer } from "./blocks/BlockRenderer";

export function BlockGallery() {
  const [activeIds, setActiveIds] = useState<ReadonlySet<string>>(() => new Set());

  const allActive = activeIds.size === BLOCK_GALLERY_ENTRIES.length;

  const toggleAll = () => {
    if (allActive) {
      setActiveIds(new Set());
    } else {
      setActiveIds(new Set(BLOCK_GALLERY_ENTRIES.map((entry) => entry.id)));
    }
  };

  const toggleOne = (id: string) => {
    setActiveIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  return (
    <section className="gallery" aria-labelledby="gallery-heading">
      <div className="gallery__header">
        <div>
          <h1 id="gallery-heading">Lesson Block Gallery</h1>
          <p className="gallery__subtitle">
            All {BLOCK_GALLERY_ENTRIES.length} interactive block components from{" "}
            <code>content/BLOCKS.md</code>. Toggle the cue state to preview narration highlights and
            animations.
          </p>
        </div>

        <button
          type="button"
          className="btn btn--secondary"
          aria-pressed={allActive}
          onClick={toggleAll}
        >
          {allActive ? "Clear all cues" : "Highlight all cues"}
        </button>
      </div>

      <div className="gallery__grid">
        {BLOCK_GALLERY_ENTRIES.map((entry) => {
          const isActive = activeIds.has(entry.id);
          return (
            <article key={entry.id} className="gallery-item">
              <div className="gallery-item__meta">
                <div>
                  <h2 className="gallery-item__title">
                    <code>{entry.title}</code>
                  </h2>
                  <p className="gallery-item__desc">{entry.description}</p>
                </div>
                <button
                  type="button"
                  className="btn btn--chip"
                  aria-pressed={isActive}
                  onClick={() => {
                    toggleOne(entry.id);
                  }}
                >
                  {isActive ? "Cue active" : "Preview cue"}
                </button>
              </div>
              <BlockRenderer block={entry.block} active={isActive} />
            </article>
          );
        })}
      </div>
    </section>
  );
}
