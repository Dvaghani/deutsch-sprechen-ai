import { ListMusic, Loader2, Square } from "lucide-react";
import { useEffect, useId, useMemo, useRef } from "react";

import { pictureUrl } from "../../api/client";
import { germanAudioId, useAudioPlayback } from "../../contexts/audioPlayback";
import { assignSpeakerVoices } from "../../domain/dialogueVoices";
import type { DialogueBlock as DialogueBlockData } from "../../domain/schemas";
import { HighlightedGerman } from "../HighlightedGerman";
import { SpeakButton } from "../SpeakButton";

export interface DialogueBlockProps {
  readonly block: DialogueBlockData;
  readonly active?: boolean;
}

export function DialogueBlock({ block, active = false }: DialogueBlockProps) {
  const firstSpeaker = block.lines[0]?.speaker;
  const audio = useAudioPlayback();
  const { stopAll } = audio;
  const blockId = useId();
  const voices = useMemo(() => assignSpeakerVoices(block.lines), [block.lines]);
  const conversationId = (index: number) => `conversation:${blockId}:${String(index)}`;
  const isConversationClip = (id: string | null) => id?.startsWith(`conversation:${blockId}:`);
  const conversationActive =
    isConversationClip(audio.activeId) === true || isConversationClip(audio.loadingId) === true;
  const conversationActiveRef = useRef(false);
  useEffect(() => {
    conversationActiveRef.current = conversationActive;
  }, [conversationActive]);

  // Leaving the slide (this block unmounting) must not leave the conversation talking.
  useEffect(() => {
    return () => {
      if (conversationActiveRef.current) {
        stopAll();
      }
    };
  }, [stopAll]);

  const playConversation = () => {
    if (conversationActive) {
      stopAll();
      return;
    }
    void audio.playGermanSequence(
      block.lines.map((line) => ({ text: line.de, voice: voices.get(line.speaker) })),
      conversationId,
    );
  };

  return (
    <section
      className={`block block-dialogue${active ? " block--active" : ""}`}
      data-block-type="dialogue"
      data-active={active ? "true" : "false"}
      aria-label={block.title_en ?? "Dialogue"}
    >
      <div className="dialogue__head">
        {block.title_en !== null ? <h4 className="block__heading">{block.title_en}</h4> : null}
        <button
          type="button"
          className={`speak-btn speak-btn--sm dialogue__play${conversationActive ? " speak-btn--playing" : ""}`}
          aria-label={conversationActive ? "Stop conversation" : "Play conversation"}
          aria-pressed={conversationActive}
          title={conversationActive ? "Stop conversation" : "Play conversation"}
          onClick={playConversation}
        >
          {conversationActive && audio.activeId === null ? (
            <Loader2 size={16} className="icon-spin" aria-hidden="true" />
          ) : conversationActive ? (
            <Square size={13} fill="currentColor" aria-hidden="true" />
          ) : (
            <ListMusic size={16} aria-hidden="true" />
          )}
        </button>
      </div>
      <ol className="dialogue__list">
        {block.lines.map((line, index) => {
          const isSecondary = line.speaker !== firstSpeaker;
          const voice = voices.get(line.speaker);
          const clipIds = [conversationId(index), germanAudioId(line.de, voice)];
          const isPlaying = clipIds.some((id) => id === audio.activeId || id === audio.loadingId);
          return (
            <li
              key={`${line.speaker}-${String(index)}`}
              className={`dialogue-line${isSecondary ? " dialogue-line--secondary" : ""}${isPlaying ? " dialogue-line--playing" : ""}`}
              data-playing={isPlaying ? "true" : "false"}
            >
              <div className="dialogue-line__avatar">
                {line.avatar !== null ? (
                  <img
                    src={pictureUrl(line.avatar)}
                    alt={line.speaker}
                    width="36"
                    height="36"
                    loading="lazy"
                  />
                ) : (
                  <span className="dialogue-line__initial" aria-hidden="true">
                    {line.speaker.slice(0, 1).toUpperCase()}
                  </span>
                )}
              </div>

              <div className="dialogue-line__bubble">
                <div className="dialogue-line__meta">
                  <span className="dialogue-line__speaker">{line.speaker}</span>
                  <SpeakButton text={line.de} voice={voice} size="xs" />
                </div>
                <p className="dialogue-line__de">
                  <HighlightedGerman text={line.de} highlight={line.highlight} />
                </p>
                <p className="dialogue-line__en">{line.en}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
