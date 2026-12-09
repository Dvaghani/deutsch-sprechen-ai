import { pictureUrl } from "../../api/client";
import type { PictureSceneBlock as PictureSceneBlockData } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";

export interface PictureSceneBlockProps {
  readonly block: PictureSceneBlockData;
  readonly active?: boolean;
}

function humanizePictureId(pictureId: string): string {
  return pictureId.replaceAll("_", " ");
}

export function PictureSceneBlock({ block, active = false }: PictureSceneBlockProps) {
  return (
    <figure
      className={`block block-picture-scene${active ? " block--active" : ""}`}
      data-block-type="picture_scene"
      data-active={active ? "true" : "false"}
    >
      <div className="block-picture-scene__grid">
        {block.pictures.map((item, index) => (
          <div key={`${item.picture}-${String(index)}`} className="picture-scene__item">
            <img
              src={pictureUrl(item.picture)}
              alt={item.label_de ?? humanizePictureId(item.picture)}
              width="64"
              height="64"
              loading="lazy"
            />
            {item.label_de !== null ? (
              <span lang="de" className="picture-scene__label">
                <GermanWords text={item.label_de} />
              </span>
            ) : null}
          </div>
        ))}
      </div>
      {block.caption_en !== null ? (
        <figcaption className="block__caption">{block.caption_en}</figcaption>
      ) : null}
    </figure>
  );
}
