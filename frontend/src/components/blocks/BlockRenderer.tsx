import type { Block } from "../../domain/schemas";
import { ArticleTableBlock } from "./ArticleTableBlock";
import { CalloutBlock } from "./CalloutBlock";
import { ClockBlock } from "./ClockBlock";
import { ConjugationTableBlock } from "./ConjugationTableBlock";
import { ContrastPairBlock } from "./ContrastPairBlock";
import { DialogueBlock } from "./DialogueBlock";
import { NounCardBlock } from "./NounCardBlock";
import { PictureSceneBlock } from "./PictureSceneBlock";
import { SeparableVerbBlock } from "./SeparableVerbBlock";
import { TransformBlock } from "./TransformBlock";
import { VocabGridBlock } from "./VocabGridBlock";
import { WordOrderBlock } from "./WordOrderBlock";

export interface BlockRendererProps {
  readonly block: Block;
  readonly active?: boolean;
  /** Dialogue blocks only: called when the whole conversation has played to its end. */
  readonly onDialogueFinished?: () => void;
  /** Dialogue blocks only: show the labelled "Listen to the conversation" button. */
  readonly prominentDialoguePlay?: boolean;
}

/**
 * Exhaustive renderer for all 12 lesson block types.
 */
export function BlockRenderer({
  block,
  active = false,
  onDialogueFinished,
  prominentDialoguePlay = false,
}: BlockRendererProps) {
  switch (block.type) {
    case "noun_card":
      return <NounCardBlock block={block} active={active} />;
    case "vocab_grid":
      return <VocabGridBlock block={block} active={active} />;
    case "picture_scene":
      return <PictureSceneBlock block={block} active={active} />;
    case "article_table":
      return <ArticleTableBlock block={block} active={active} />;
    case "transform":
      return <TransformBlock block={block} active={active} />;
    case "word_order":
      return <WordOrderBlock block={block} active={active} />;
    case "separable_verb":
      return <SeparableVerbBlock block={block} active={active} />;
    case "conjugation_table":
      return <ConjugationTableBlock block={block} active={active} />;
    case "contrast_pair":
      return <ContrastPairBlock block={block} active={active} />;
    case "dialogue":
      return (
        <DialogueBlock
          block={block}
          active={active}
          onConversationFinished={onDialogueFinished}
          prominentPlay={prominentDialoguePlay}
        />
      );
    case "clock":
      return <ClockBlock block={block} active={active} />;
    case "callout":
      return <CalloutBlock block={block} active={active} />;
  }
}
