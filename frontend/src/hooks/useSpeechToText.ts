import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Language } from "../types";
import { tr } from "../i18n";

const MAX_RECORD_SECONDS = 90;

const SPEECH_LOCALES: Record<Language, string> = {
  en: "en-IN",
  hi: "hi-IN",
  mr: "mr-IN",
};

function pickRecorderMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  const preferred = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/ogg",
    "audio/mp4",
  ];
  for (const mime of preferred) {
    if (MediaRecorder.isTypeSupported(mime)) return mime;
  }
  return "";
}

function mapMediaError(err: unknown, language: Language): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return tr(
      language,
      "Microphone permission was denied. Allow mic access in your browser.",
      "माइक्रोफ़ोन की अनुमति रोकी गई है। ब्राउज़र में माइक की अनुमति दें।",
      "मायक्रोफोन परवानगी नाकारली आहे. ब्राउझरमध्ये माइकची परवानगी द्या."
    );
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return tr(
      language,
      "No microphone was found on this PC.",
      "इस PC पर कोई माइक्रोफ़ोन नहीं मिला।",
      "या PC वर कोणताही मायक्रोफोन सापडला नाही."
    );
  }
  if (name === "NotReadableError") {
    return tr(
      language,
      "Microphone is busy in another app. Close it and try again.",
      "माइक्रोफ़ोन किसी अन्य ऐप में उपयोग हो रहा है।",
      "मायक्रोफोन दुसऱ्या अ‍ॅपमध्ये वापरला जात आहे."
    );
  }
  return tr(
    language,
    "Could not start microphone recording. You can also press Win + H.",
    "माइक्रोफ़ोन रिकॉर्डिंग शुरू नहीं हो सकी। आप Win + H भी दबा सकते हैं।",
    "मायक्रोफोन रेकॉर्डिंग सुरू होऊ शकले नाही. तुम्ही Win + H देखील वापरू शकता."
  );
}

interface UseSpeechToTextOptions {
  language: Language;
  localOnly: boolean;
  onFinalText: (chunk: string) => void;
}

export function useSpeechToText({ language, localOnly, onFinalText }: UseSpeechToTextOptions) {
  const [supported] = useState<boolean>(
    () =>
      typeof navigator !== "undefined" &&
      Boolean(navigator.mediaDevices?.getUserMedia) &&
      typeof MediaRecorder !== "undefined"
  );
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const cancelNextRef = useRef(false);
  const onFinalRef = useRef(onFinalText);
  const langRef = useRef(language);

  useEffect(() => {
    onFinalRef.current = onFinalText;
  }, [onFinalText]);

  useEffect(() => {
    langRef.current = language;
  }, [language]);

  const releaseMedia = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    recorderRef.current = null;
    setListening(false);
    setElapsedSec(0);
  }, []);

  const stop = useCallback((cancel = false) => {
    cancelNextRef.current = cancel;
    const rec = recorderRef.current;
    if (rec && rec.state !== "inactive") {
      try {
        rec.stop();
      } catch {
        releaseMedia();
      }
    } else {
      releaseMedia();
    }
  }, [releaseMedia]);

  // Cancel cleanly if user switches language or enables local-only while recording.
  useEffect(() => {
    if (recorderRef.current) {
      stop(true);
    }
    setError(null);
  }, [language, localOnly, stop]);

  useEffect(() => {
    return () => {
      stop(true);
    };
  }, [stop]);

  const start = useCallback(async () => {
    setError(null);
    if (transcribing) return;
    if (localOnly) {
      setError(
        tr(
          language,
          "Voice transcription is disabled in Local-only mode. Turn it off or press Win + H.",
          "लोकल-ओनली मोड में वॉइस इनपुट बंद है। इसे बंद करें या Win + H दबाएँ।",
          "लोकल-ओन्ली मोडमध्ये व्हॉइस इनपुट बंद आहे. ते बंद करा किंवा Win + H दाबा."
        )
      );
      return;
    }
    if (!supported) {
      setError(
        tr(
          language,
          "Microphone recording is not supported in this browser. Press Win + H instead.",
          "इस ब्राउज़र में रिकॉर्डिंग समर्थित नहीं है। इसके बजाय Win + H दबाएँ।",
          "या ब्राउझरमध्ये रेकॉर्डिंग उपलब्ध नाही. त्याऐवजी Win + H दाबा."
        )
      );
      return;
    }

    cancelNextRef.current = false;
    chunksRef.current = [];

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      setError(mapMediaError(err, language));
      return;
    }

    const mimeType = pickRecorderMime();
    let recorder: MediaRecorder;
    try {
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    } catch (err) {
      stream.getTracks().forEach((track) => track.stop());
      setError(mapMediaError(err, language));
      return;
    }

    streamRef.current = stream;
    recorderRef.current = recorder;

    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) {
        chunksRef.current.push(ev.data);
      }
    };

    recorder.onstop = async () => {
      const shouldCancel = cancelNextRef.current;
      const recordedType = recorder.mimeType || mimeType || "audio/webm";
      const chunks = chunksRef.current;
      chunksRef.current = [];
      releaseMedia();

      if (shouldCancel) return;
      const blob = new Blob(chunks, { type: recordedType });
      if (blob.size < 256) {
        setError(
          tr(
            langRef.current,
            "No audio captured. Hold briefly while speaking and try again.",
            "कोई आवाज़ रिकॉर्ड नहीं हुई। कृपया फिर से बोलें।",
            "कोणताही आवाज रेकॉर्ड झाला नाही. कृपया पुन्हा बोला."
          )
        );
        return;
      }

      setTranscribing(true);
      try {
        const res = await api.transcribeSpeech(blob, langRef.current);
        if (res.transcript.trim()) {
          onFinalRef.current(res.transcript.trim());
        } else {
          setError(
            tr(
              langRef.current,
              "No clear speech detected. Try speaking closer to the mic.",
              "कोई स्पष्ट आवाज़ नहीं मिली। कृपया फिर से प्रयास करें।",
              "स्पष्ट आवाज ऐकू आला नाही. कृपया पुन्हा प्रयत्न करा."
            )
          );
        }
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : tr(
                langRef.current,
                "Transcription failed. Try again or press Win + H.",
                "ऑडियो ट्रांसक्राइब नहीं हो सका। फिर कोशिश करें या Win + H दबाएँ।",
                "ऑडिओ ट्रान्सक्राइब होऊ शकला नाही. पुन्हा प्रयत्न करा किंवा Win + H दाबा."
              )
        );
      } finally {
        setTranscribing(false);
      }
    };

    try {
      recorder.start();
    } catch (err) {
      releaseMedia();
      setError(mapMediaError(err, language));
      return;
    }

    setListening(true);
    setElapsedSec(0);
    const startedAt = Date.now();
    timerRef.current = window.setInterval(() => {
      const secs = Math.floor((Date.now() - startedAt) / 1000);
      setElapsedSec(secs);
      if (secs >= MAX_RECORD_SECONDS) {
        stop(false);
      }
    }, 500);
  }, [language, localOnly, releaseMedia, stop, supported, transcribing]);

  const toggle = useCallback(() => {
    if (listening) {
      stop(false);
    } else {
      void start();
    }
  }, [listening, start, stop]);

  return {
    supported,
    listening,
    transcribing,
    elapsedSec,
    error,
    disabled: !supported || localOnly || transcribing,
    locale: SPEECH_LOCALES[language],
    toggle,
    stop: () => stop(false),
    clearError: () => setError(null),
  };
}
