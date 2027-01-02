import { useCallback, useEffect, useRef, useState } from "react";
import type { Language } from "../types";
import { tr } from "../i18n";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionResultListLike {
  length: number;
  [index: number]: SpeechRecognitionResultLike;
}

interface SpeechRecognitionEventLike extends Event {
  results: SpeechRecognitionResultListLike;
}

interface SpeechRecognitionErrorEventLike extends Event {
  error: string;
}

interface SpeechRecognitionLike extends EventTarget {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onstart: ((ev: Event) => void) | null;
  onend: ((ev: Event) => void) | null;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: SpeechRecognitionErrorEventLike) => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

declare global {
  interface Window {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  }
}

const SPEECH_LOCALES: Record<Language, string> = {
  en: "en-IN",
  hi: "hi-IN",
  mr: "mr-IN",
};

function getRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  return window.SpeechRecognition ?? window.webkitSpeechRecognition ?? null;
}

function mapSpeechError(code: string, language: Language): string {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return tr(
        language,
        "Microphone access was blocked. Allow mic permission in your browser.",
        "माइक्रोफ़ोन की अनुमति रोकी गई है। ब्राउज़र में माइक की अनुमति दें।",
        "मायक्रोफोन परवानगी नाकारली आहे. ब्राउझरमध्ये माइकची परवानगी द्या."
      );
    case "audio-capture":
      return tr(
        language,
        "No microphone was found on this PC.",
        "इस PC पर कोई माइक्रोफ़ोन नहीं मिला।",
        "या PC वर कोणताही मायक्रोफोन सापडला नाही."
      );
    case "no-speech":
      return tr(
        language,
        "No speech detected. Try speaking closer to the mic.",
        "कोई आवाज़ नहीं सुनी गई। कृपया फिर से बोलें।",
        "कोणताही आवाज ऐकू आला नाही. कृपया पुन्हा बोला."
      );
    case "network":
      return tr(
        language,
        "Browser speech service could not be reached. Check your connection.",
        "ब्राउज़र वॉइस सेवा से कनेक्शन नहीं हो सका।",
        "ब्राउझर व्हॉइस सेवेशी संपर्क होऊ शकला नाही."
      );
    default:
      return tr(
        language,
        "Voice input stopped unexpectedly. You can keep typing.",
        "वॉइस इनपुट रुक गया। आप टाइप करना जारी रख सकते हैं।",
        "व्हॉइस इनपुट थांबले. तुम्ही टाइप करणे सुरू ठेवू शकता."
      );
  }
}

interface UseSpeechToTextOptions {
  language: Language;
  localOnly: boolean;
  onFinalText: (chunk: string) => void;
}

export function useSpeechToText({ language, localOnly, onFinalText }: UseSpeechToTextOptions) {
  const [supported] = useState<boolean>(() => getRecognitionCtor() !== null);
  const [listening, setListening] = useState(false);
  const [interimText, setInterimText] = useState("");
  const [error, setError] = useState<string | null>(null);

  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const finalSeenCountRef = useRef(0);
  const onFinalRef = useRef(onFinalText);
  const langRef = useRef(language);

  useEffect(() => {
    onFinalRef.current = onFinalText;
  }, [onFinalText]);

  useEffect(() => {
    langRef.current = language;
  }, [language]);

  const stop = useCallback(() => {
    const rec = recRef.current;
    if (!rec) return;
    try {
      rec.stop();
    } catch {
      // Ignore stop errors when already inactive.
    }
  }, []);

  const abortAndReset = useCallback(() => {
    const rec = recRef.current;
    recRef.current = null;
    if (rec) {
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      rec.onstart = null;
      try {
        rec.abort();
      } catch {
        // Ignore abort errors on teardown.
      }
    }
    setListening(false);
    setInterimText("");
    finalSeenCountRef.current = 0;
  }, []);

  // Abort cleanly if user switches language or enables local-only mode while recording.
  useEffect(() => {
    if (recRef.current) {
      abortAndReset();
    }
    setError(null);
  }, [language, localOnly, abortAndReset]);

  useEffect(() => {
    return () => {
      abortAndReset();
    };
  }, [abortAndReset]);

  const start = useCallback(() => {
    setError(null);
    if (localOnly) {
      setError(
        tr(
          language,
          "Voice input is disabled in Local-only mode because browser speech recognition uses a cloud service.",
          "लोकल-ओनली मोड में वॉइस इनपुट बंद है क्योंकि ब्राउज़र स्पीच सेवा क्लाउड का उपयोग करती है।",
          "लोकल-ओन्ली मोडमध्ये व्हॉइस इनपुट बंद आहे कारण ब्राउझर स्पीच सेवा क्लाउड वापरते."
        )
      );
      return;
    }
    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      setError(
        tr(
          language,
          "Voice input requires Microsoft Edge or Google Chrome.",
          "वॉइस इनपुट के लिए Microsoft Edge या Google Chrome उपयोग करें।",
          "व्हॉइस इनपुटसाठी Microsoft Edge किंवा Google Chrome वापरा."
        )
      );
      return;
    }

    abortAndReset();
    const rec = new Ctor();
    rec.lang = SPEECH_LOCALES[language];
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    finalSeenCountRef.current = 0;

    rec.onstart = () => {
      setListening(true);
      setInterimText("");
    };

    rec.onresult = (event) => {
      let newFinal = "";
      let interim = "";
      const total = event.results.length;
      for (let i = 0; i < total; i += 1) {
        const res = event.results[i];
        const text = res[0]?.transcript?.trim() ?? "";
        if (!text) continue;
        if (res.isFinal) {
          if (i >= finalSeenCountRef.current) {
            newFinal = newFinal ? `${newFinal} ${text}` : text;
            finalSeenCountRef.current = i + 1;
          }
        } else {
          interim = interim ? `${interim} ${text}` : text;
        }
      }
      if (newFinal) {
        onFinalRef.current(newFinal);
      }
      setInterimText(interim);
    };

    rec.onerror = (event) => {
      if (event.error === "aborted") return;
      setError(mapSpeechError(event.error, langRef.current));
    };

    rec.onend = () => {
      if (recRef.current === rec) {
        recRef.current = null;
      }
      setListening(false);
      setInterimText("");
      finalSeenCountRef.current = 0;
    };

    recRef.current = rec;
    try {
      rec.start();
    } catch {
      abortAndReset();
      setError(mapSpeechError("unknown", language));
    }
  }, [abortAndReset, language, localOnly]);

  const toggle = useCallback(() => {
    if (listening) {
      stop();
    } else {
      start();
    }
  }, [listening, start, stop]);

  return {
    supported,
    listening,
    interimText,
    error,
    disabled: !supported || localOnly,
    locale: SPEECH_LOCALES[language],
    toggle,
    stop,
    clearError: () => setError(null),
  };
}
