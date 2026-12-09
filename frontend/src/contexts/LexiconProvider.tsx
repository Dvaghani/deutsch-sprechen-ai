import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import type { ApiClient } from "../api/client";
import { LexiconPopup } from "../components/LexiconPopup";
import type { Lexicon } from "../domain/schemas";
import {
  LexiconContext,
  lookupLexiconWord,
  type ActiveWordPopup,
  type LexiconContextValue,
} from "./lexicon";

export interface LexiconProviderProps {
  readonly apiClient: ApiClient;
  readonly children: ReactNode;
}

/**
 * Fetches GET /api/lexicon once per page load and keeps it in memory for instant zero-network
 * word lookups. Renders the anchored LEO-style dictionary popup whenever a German word is clicked.
 */
export function LexiconProvider({ apiClient, children }: LexiconProviderProps) {
  const [lexicon, setLexicon] = useState<Lexicon | null>(null);
  const [activePopup, setActivePopup] = useState<ActiveWordPopup | null>(null);
  const [canAskTutor, setCanAskTutor] = useState(false);

  const askTutorHandlerRef = useRef<((question: string) => void) | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    apiClient
      .getLexicon(controller.signal)
      .then((loaded) => {
        if (!controller.signal.aborted) {
          setLexicon(loaded);
        }
      })
      .catch(() => {
        // Non-blocking: missing words gracefully show "Not in the lesson dictionary yet".
      });
    return () => {
      controller.abort();
    };
  }, [apiClient]);

  const lookupWord = useCallback(
    (rawWord: string) => lookupLexiconWord(lexicon, rawWord),
    [lexicon],
  );

  const openWord = useCallback((rawWord: string, anchorEl: HTMLElement) => {
    setActivePopup({ word: rawWord, anchorEl });
  }, []);

  const closePopup = useCallback(() => {
    setActivePopup(null);
  }, []);

  const registerAskTutor = useCallback((handler: ((question: string) => void) | null) => {
    askTutorHandlerRef.current = handler;
    setCanAskTutor(handler !== null);
  }, []);

  const askTutorAboutWord = useCallback((rawWord: string) => {
    const handler = askTutorHandlerRef.current;
    if (handler !== null) {
      handler(`What does '${rawWord}' mean here?`);
    }
    setActivePopup(null);
  }, []);

  const value = useMemo<LexiconContextValue>(
    () => ({
      lexicon,
      activePopup,
      canAskTutor,
      lookupWord,
      openWord,
      closePopup,
      registerAskTutor,
      askTutorAboutWord,
    }),
    [
      lexicon,
      activePopup,
      canAskTutor,
      lookupWord,
      openWord,
      closePopup,
      registerAskTutor,
      askTutorAboutWord,
    ],
  );

  return (
    <LexiconContext.Provider value={value}>
      {children}
      {activePopup !== null ? (
        <LexiconPopup
          word={activePopup.word}
          anchorEl={activePopup.anchorEl}
          lookup={lookupWord(activePopup.word)}
          canAskTutor={canAskTutor}
          onAskTutor={askTutorAboutWord}
          onClose={closePopup}
        />
      ) : null}
    </LexiconContext.Provider>
  );
}
