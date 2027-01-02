import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, CheckCircle2, Plus, RefreshCw, Trash2 } from "lucide-react";
import type {
  AppSettings,
  BrowserMode,
  DefaultBrowser,
  DiscoveredModel,
  Language,
  ModelRoute,
  ProviderStatus,
  SystemProfile,
} from "../types";
import { pickLocalizedMessage, tr } from "../i18n";

interface SettingsViewProps {
  settings: AppSettings;
  providers: ProviderStatus[];
  systemProfile: SystemProfile | null;
  onSaveSettings: (patch: Partial<AppSettings>) => Promise<void>;
  onSaveKey: (provider: string, apiKey: string) => Promise<void>;
  onListModels: (provider: string, baseUrl: string) => Promise<{
    ok: boolean;
    models: DiscoveredModel[];
    message_en: string;
    message_hi: string;
  }>;
  onTestConnection: (provider: string, model: string, baseUrl: string) => Promise<string>;
  onGenerateDemo: (targetDir: string, renamedLab: boolean) => Promise<void>;
  onClearLogs: () => Promise<void>;
  onEmptyTrash: () => Promise<void>;
  onOpenBrowserProfile: () => Promise<void>;
}

const PROVIDER_LABELS: Record<string, string> = {
  gemini: "Gemini",
  groq: "Groq",
  openrouter: "OpenRouter",
  ollama: "Ollama (local)",
  lmstudio: "LM Studio (local)",
};

export function SettingsView({
  settings,
  providers,
  systemProfile,
  onSaveSettings,
  onSaveKey,
  onListModels,
  onTestConnection,
  onGenerateDemo,
  onClearLogs,
  onEmptyTrash,
  onOpenBrowserProfile,
}: SettingsViewProps) {
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [keyFeedback, setKeyFeedback] = useState<string | null>(null);
  const [folderInput, setFolderInput] = useState("");
  const [demoFolderInput, setDemoFolderInput] = useState("");
  const [renamedDemo, setRenamedDemo] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [routeTestResults, setRouteTestResults] = useState<Record<string, string>>({});

  const [modelsByProvider, setModelsByProvider] = useState<Record<string, DiscoveredModel[]>>({});
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelsStatus, setModelsStatus] = useState<string | null>(null);
  const [customModel, setCustomModel] = useState("");
  const [fallbackProvider, setFallbackProvider] = useState(settings.provider);
  const [fallbackModel, setFallbackModel] = useState("");

  const lang = settings.language;
  const currentProvider = providers.find((p) => p.provider === settings.provider);
  const isLocalProvider = currentProvider?.is_local ?? false;
  const availableModels = modelsByProvider[settings.provider] ?? [];
  const routes: ModelRoute[] =
    settings.model_routes && settings.model_routes.length > 0
      ? settings.model_routes
      : [{ provider: settings.provider, model: settings.model, base_url: settings.base_url }];

  const fetchModelsFor = async (provider: string, baseUrl = "") => {
    setLoadingModels(true);
    setModelsStatus(
      tr(lang, "Fetching models from provider...", "मॉडल सूची लोड हो रही है...", "प्रदात्याकडून मॉडेल्स आणत आहे...")
    );
    try {
      const res = await onListModels(provider, baseUrl);
      if (res.ok) {
        setModelsByProvider((prev) => ({ ...prev, [provider]: res.models }));
      }
      setModelsStatus(pickLocalizedMessage(res, lang));
      if (res.ok && res.models.length > 0 && provider === fallbackProvider && !fallbackModel) {
        setFallbackModel(res.models[0].id);
      }
    } finally {
      setLoadingModels(false);
    }
  };

  useEffect(() => {
    const info = providers.find((p) => p.provider === settings.provider);
    if (info && (info.has_api_key || info.is_local) && !modelsByProvider[settings.provider]) {
      void fetchModelsFor(settings.provider, settings.base_url);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.provider, providers.length]);

  const handleSaveKey = async () => {
    if (!apiKeyInput.trim()) return;
    await onSaveKey(settings.provider, apiKeyInput.trim());
    setApiKeyInput(""); // Never keep key in UI state after saving.
    setKeyFeedback(
      tr(
        lang,
        "Saved securely in Windows Credential Manager.",
        "Windows Credential Manager में सुरक्षित रूप से सहेजी गई।",
        "Windows Credential Manager मध्ये सुरक्षितपणे जतन केले."
      )
    );
    // Auto-discover available models immediately after saving a key.
    await fetchModelsFor(settings.provider, settings.base_url);
  };

  const handleAddFolder = async () => {
    const cleaned = folderInput.trim();
    if (!cleaned || settings.allowed_folders.includes(cleaned)) return;
    await onSaveSettings({ allowed_folders: [...settings.allowed_folders, cleaned] });
    setFolderInput("");
  };

  const saveRoutes = async (nextRoutes: ModelRoute[]) => {
    if (nextRoutes.length === 0) return;
    await onSaveSettings({ model_routes: nextRoutes });
  };

  const handleAddRoute = async (provider: string, model: string, baseUrl = "") => {
    const cleanedModel = model.trim();
    if (!cleanedModel) return;
    if (routes.some((r) => r.provider === provider && r.model === cleanedModel)) return;
    await saveRoutes([...routes, { provider, model: cleanedModel, base_url: baseUrl }]);
    setFallbackModel("");
    setCustomModel("");
  };

  const handleMoveRoute = async (idx: number, delta: -1 | 1) => {
    const target = idx + delta;
    if (target < 0 || target >= routes.length) return;
    const copy = [...routes];
    const [item] = copy.splice(idx, 1);
    copy.splice(target, 0, item);
    await saveRoutes(copy);
  };

  const handleRemoveRoute = async (idx: number) => {
    if (routes.length <= 1) return;
    await saveRoutes(routes.filter((_, i) => i !== idx));
  };

  const fallbackChoices = modelsByProvider[fallbackProvider] ?? [];

  return (
    <div className="page-scroll">
      <div className="page-header">
        <h1 className="page-title">{tr(lang, "Settings", "सेटिंग्स", "सेटिंग्ज")}</h1>
      </div>

      <div className="settings-grid">
        <section className="settings-section">
          <h2>{tr(lang, "AI provider and models", "AI प्रदाता और मॉडल चयन", "AI प्रदाता आणि मॉडेल्स")}</h2>

          <div className="field">
            <label>{tr(lang, "Provider", "प्रदाता चुनें", "प्रदाता निवडा")}</label>
            <select
              className="select"
              value={settings.provider}
              onChange={(e) => {
                const next = e.target.value;
                const match = providers.find((p) => p.provider === next);
                const nextModel = match?.default_model ?? settings.model;
                setFallbackProvider(next);
                setKeyFeedback(null);
                void onSaveSettings({ provider: next, model: nextModel });
                if (match?.has_api_key || match?.is_local) {
                  void fetchModelsFor(next, "");
                }
              }}
            >
              {["gemini", "groq", "openrouter", "ollama", "lmstudio"].map((p) => {
                const info = providers.find((item) => item.provider === p);
                const suffix = info?.is_local
                  ? ""
                  : info?.has_api_key
                    ? tr(lang, " · key saved", " · कुंजी सहेजी गई", " · किल्ली जतन")
                    : tr(lang, " · no key", " · कुंजी नहीं", " · किल्ली नाही");
                return (
                  <option key={p} value={p}>
                    {PROVIDER_LABELS[p]}{suffix}
                  </option>
                );
              })}
            </select>
          </div>

          {!isLocalProvider && (
            <div className="field">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                <label style={{ margin: 0 }}>{tr(lang, "API key", "API कुंजी", "API किल्ली")}</label>
                {currentProvider?.has_api_key ? (
                  <span className="badge status-ok">
                    <CheckCircle2 size={14} strokeWidth={1.85} />
                    {tr(lang, "Saved in Credential Manager", "Credential Manager में सहेजी गई", "Credential Manager मध्ये जतन")}
                  </span>
                ) : (
                  <span className="badge risk-medium">
                    <span className="badge-dot" />
                    {tr(lang, "Not set", "सेट नहीं है", "सेट नाही")}
                  </span>
                )}
              </div>
              <div className="input-row">
                <input
                  className="input mono"
                  type="password"
                  placeholder={
                    currentProvider?.has_api_key
                      ? tr(
                          lang,
                          "•••••••••••• (paste a new key to replace)",
                          "•••••••••••• (बदलने के लिए नई कुंजी पेस्ट करें)",
                          "•••••••••••• (बदलण्यासाठी नवीन किल्ली पेस्ट करा)"
                        )
                      : tr(
                          lang,
                          "Enter key to save securely",
                          "सुरक्षित रूप से सहेजने के लिए कुंजी दर्ज करें",
                          "सुरक्षितपणे जतन करण्यासाठी किल्ली टाका"
                        )
                  }
                  value={apiKeyInput}
                  onChange={(e) => {
                    setApiKeyInput(e.target.value);
                    if (keyFeedback) setKeyFeedback(null);
                  }}
                />
                <button
                  type="button"
                  className="btn"
                  disabled={!apiKeyInput.trim()}
                  onClick={() => void handleSaveKey()}
                >
                  {currentProvider?.has_api_key
                    ? tr(lang, "Replace key", "कुंजी बदलें", "किल्ली बदला")
                    : tr(lang, "Save key", "कुंजी सहेजें", "किल्ली जतन करा")}
                </button>
              </div>
              {keyFeedback && (
                <div style={{ fontSize: 12, color: "var(--ok)" }}>{keyFeedback}</div>
              )}
            </div>
          )}

          {isLocalProvider && (
            <div className="field">
              <label>{tr(lang, "Local endpoint URL (optional)", "लोकल बेस URL (वैकल्पिक)", "लोकल बेस URL (ऐच्छिक)")}</label>
              <input
                className="input mono"
                placeholder="Default loopback URL"
                value={settings.base_url}
                onChange={(e) => void onSaveSettings({ base_url: e.target.value })}
              />
            </div>
          )}

          <div className="field">
            <label>
              {tr(lang, "Primary model", "उपलब्ध मॉडल (API से)", "मुख्य मॉडेल")}{" "}
              {modelsStatus && <span className="muted">· {modelsStatus}</span>}
            </label>
            <div className="input-row">
              {availableModels.length > 0 ? (
                <select
                  className="select mono"
                  value={settings.model}
                  onChange={(e) => void onSaveSettings({ model: e.target.value })}
                >
                  {!availableModels.some((m) => m.id === settings.model) && (
                    <option value={settings.model}>{settings.model} (custom)</option>
                  )}
                  {availableModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id}
                      {m.display_name !== m.id ? ` — ${m.display_name}` : ""}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  className="input mono"
                  value={settings.model}
                  onChange={(e) => void onSaveSettings({ model: e.target.value })}
                />
              )}
              <button
                type="button"
                className="btn"
                disabled={loadingModels}
                onClick={() => void fetchModelsFor(settings.provider, settings.base_url)}
              >
                <RefreshCw size={16} strokeWidth={1.75} />
                {tr(lang, "Fetch models", "लोड करें", "लोड करा")}
              </button>
            </div>
          </div>

          <div className="toolbar-group">
            <button
              type="button"
              className="btn btn-primary"
              onClick={async () => {
                setTestResult("Testing...");
                const msg = await onTestConnection(settings.provider, settings.model, settings.base_url);
                setTestResult(msg);
              }}
            >
              {tr(lang, "Test connection", "कनेक्शन जाँचें", "कनेक्शन तपासा")}
            </button>
            {testResult && <span className="secondary" style={{ fontSize: 12 }}>{testResult}</span>}
          </div>
        </section>

        <section className="settings-section">
          <h2>{tr(lang, "Model priority and fallback order", "मॉडल प्राथमिकता और फ़ॉलबैक क्रम", "मॉडेल प्राधान्य व फॉलबॅक क्रम")}</h2>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>
            {tr(
              lang,
              "Requests try routes top-to-bottom. On rate limit (429), outage, or missing key, Worklet falls back to the next route automatically.",
              "प्राथमिक मॉडल दर-सीमा (429), टाइमआउट या ऑफ़लाइन होने पर Worklet क्रम से अगले फ़ॉलबैक मॉडल पर स्विच करता है।",
              "प्राथमिक मॉडेल मर्यादा (429), टाइमआउट किंवा ऑफलाइन असल्यास Worklet पुढील मॉडेलकडे आपोआप जातो."
            )}
          </p>

          <div className="folder-chip-list">
            {routes.map((route, idx) => {
              const routeKey = `${route.provider}:${route.model}:${idx}`;
              const resultText = routeTestResults[routeKey];
              return (
                <div className="step-row" key={routeKey} style={{ gridTemplateColumns: "auto minmax(0, 1fr) auto", alignItems: "center" }}>
                  <span className={`badge ${idx === 0 ? "status-ok" : ""}`}>
                    {idx === 0 ? tr(lang, "Primary", "प्राथमिक", "प्राथमिक") : `Fallback ${idx}`}
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <div className="mono" style={{ fontSize: 13 }}>
                      {PROVIDER_LABELS[route.provider] ?? route.provider} / <strong>{route.model}</strong>
                    </div>
                    {resultText && <div className="muted" style={{ fontSize: 11 }}>{resultText}</div>}
                  </div>
                  <div className="toolbar-group" style={{ gap: 4 }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-quiet"
                      title="Test route"
                      onClick={async () => {
                        setRouteTestResults((p) => ({ ...p, [routeKey]: "Testing..." }));
                        const msg = await onTestConnection(route.provider, route.model, route.base_url ?? "");
                        setRouteTestResults((p) => ({ ...p, [routeKey]: msg }));
                      }}
                    >
                      Test
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-quiet"
                      title="Move up (higher priority)"
                      disabled={idx === 0}
                      onClick={() => void handleMoveRoute(idx, -1)}
                    >
                      <ArrowUp size={15} strokeWidth={1.75} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-quiet"
                      title="Move down (lower priority)"
                      disabled={idx === routes.length - 1}
                      onClick={() => void handleMoveRoute(idx, 1)}
                    >
                      <ArrowDown size={15} strokeWidth={1.75} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      title="Remove route"
                      disabled={routes.length <= 1}
                      onClick={() => void handleRemoveRoute(idx)}
                    >
                      <Trash2 size={15} strokeWidth={1.75} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="field">
            <label>{tr(lang, "Add fallback model", "फ़ॉलबैक मॉडल जोड़ें", "फॉलबॅक मॉडेल जोडा")}</label>
            <div className="input-row" style={{ flexWrap: "wrap" }}>
              <select
                className="select"
                style={{ flex: "0 0 180px" }}
                value={fallbackProvider}
                onChange={(e) => {
                  const next = e.target.value;
                  setFallbackProvider(next);
                  setFallbackModel("");
                  const info = providers.find((p) => p.provider === next);
                  if ((info?.has_api_key || info?.is_local) && !modelsByProvider[next]) {
                    void fetchModelsFor(next, "");
                  }
                }}
              >
                {["gemini", "groq", "openrouter", "ollama", "lmstudio"].map((p) => (
                  <option key={p} value={p}>
                    {PROVIDER_LABELS[p]}
                  </option>
                ))}
              </select>

              {fallbackChoices.length > 0 ? (
                <select
                  className="select mono"
                  style={{ minWidth: 0, flex: "1 1 200px" }}
                  value={fallbackModel || fallbackChoices[0].id}
                  onChange={(e) => setFallbackModel(e.target.value)}
                >
                  {fallbackChoices.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  className="input mono"
                  style={{ minWidth: 0, flex: "1 1 200px" }}
                  placeholder="Model ID (or fetch models)"
                  value={customModel}
                  onChange={(e) => setCustomModel(e.target.value)}
                />
              )}

              <button
                type="button"
                className="btn"
                onClick={() =>
                  void handleAddRoute(
                    fallbackProvider,
                    fallbackChoices.length > 0 ? fallbackModel || fallbackChoices[0].id : customModel
                  )
                }
              >
                <Plus size={16} strokeWidth={1.8} />
                {tr(lang, "Add fallback", "जोड़ें", "जोडा")}
              </button>
            </div>
          </div>
        </section>

        <section className="settings-section">
          <h2>{tr(lang, "Allowed folders", "अनुमत फ़ोल्डर", "परवानगी असलेले फोल्डर्स")}</h2>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>
            {tr(
              lang,
              "Worklet's path sandbox refuses any path or symlink escaping these folders.",
              "वर्कफ़्लो केवल इन्हीं फ़ोल्डरों के भीतर फ़ाइलों को पढ़ या बदल सकते हैं।",
              "वर्कफ्लो फक्त या फोल्डर्समधील फाइल्स वाचू किंवा बदलू शकतात."
            )}
          </p>
          <div className="input-row">
            <input
              className="input mono"
              placeholder="C:\\Users\\you\\Documents\\WorkletDemo"
              value={folderInput}
              onChange={(e) => setFolderInput(e.target.value)}
            />
            <button type="button" className="btn" onClick={() => void handleAddFolder()}>
              <Plus size={16} strokeWidth={1.8} />
              {tr(lang, "Add", "जोड़ें", "जोडा")}
            </button>
          </div>
          <div className="folder-chip-list">
            {settings.allowed_folders.length === 0 ? (
              <div className="muted" style={{ fontSize: 12 }}>No allowed folders added yet.</div>
            ) : (
              settings.allowed_folders.map((folder) => (
                <div className="folder-chip mono" key={folder}>
                  <span>{folder}</span>
                  <button
                    type="button"
                    className="btn btn-sm btn-quiet"
                    onClick={() =>
                      void onSaveSettings({
                        allowed_folders: settings.allowed_folders.filter((f) => f !== folder),
                      })
                    }
                  >
                    <Trash2 size={15} strokeWidth={1.75} />
                  </button>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="settings-section">
          <h2>{tr(lang, "Browser, language, and privacy", "ब्राउज़र, भाषा और गोपनीयता", "ब्राउझर, भाषा आणि गोपनीयता")}</h2>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>
                {tr(lang, "Default browser", "डिफ़ॉल्ट ब्राउज़र", "डिफॉल्ट ब्राउझर")}
              </div>
              <div className="muted" style={{ fontSize: 12 }}>
                {tr(
                  lang,
                  "Browser used when running web workflow steps (separate Worklet profile).",
                  "वेब वर्कफ़्लो चरणों के लिए उपयोग होने वाला ब्राउज़र (अलग Worklet प्रोफ़ाइल)।",
                  "वेब वर्कफ्लो टप्प्यांसाठी वापरला जाणारा ब्राउझर (स्वतंत्र Worklet प्रोफाइल)."
                )}
              </div>
            </div>
            <select
              className="select"
              value={settings.default_browser}
              onChange={(e) =>
                void onSaveSettings({ default_browser: e.target.value as DefaultBrowser })
              }
            >
              <option value="auto">
                {tr(lang, "Auto (system default)", "ऑटो (सिस्टम डिफ़ॉल्ट)", "ऑटो (सिस्टम डिफॉल्ट)")}
              </option>
              {(
                [
                  ["msedge", "Microsoft Edge"],
                  ["chrome", "Google Chrome"],
                  ["brave", "Brave"],
                ] as const
              ).map(([bid, label]) => {
                const detected = systemProfile?.browsers.some(
                  (b) => b.id === bid || b.name === label
                );
                const status = detected
                  ? tr(lang, " · installed", " · इंस्टॉल है", " · इंस्टॉल आहे")
                  : tr(lang, " · not found", " · नहीं मिला", " · सापडला नाही");
                return (
                  <option key={bid} value={bid}>
                    {label}{systemProfile ? status : ""}
                  </option>
                );
              })}
            </select>
          </div>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>
                {tr(lang, "Browser sign-in profile", "ब्राउज़र साइन-इन प्रोफ़ाइल", "ब्राउझर साइन-इन प्रोफाइल")}
              </div>
              <div className="muted" style={{ fontSize: 12 }}>
                {tr(
                  lang,
                  "Sign in once inside Worklet's persistent profile (Chrome/Edge/Brave block automation on your everyday profile). Close the window before running workflows.",
                  "Worklet की अलग प्रोफ़ाइल में एक बार साइन इन करें (मुख्य प्रोफ़ाइल को ब्राउज़र सुरक्षा कारणों से ब्लॉक करते हैं)। रन से पहले विंडो बंद करें।",
                  "Worklet च्या स्वतंत्र प्रोफाइलमध्ये एकदा साइन इन करा. वर्कफ्लो चालवण्यापूर्वी ती विंडो बंद करा."
                )}
              </div>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => void onOpenBrowserProfile()}
            >
              {tr(lang, "Open profile to sign in", "साइन इन के लिए खोलें", "साइन इनसाठी उघडा")}
            </button>
          </div>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>{tr(lang, "Browser mode", "ब्राउज़र मोड", "ब्राउझर मोड")}</div>
              <div className="muted" style={{ fontSize: 12 }}>
                {tr(
                  lang,
                  "Auto runs headless and opens the browser visibly only when a human check or Watch requires it.",
                  "Auto ज़रूरत पर विंडो खोलता है और फिर पृष्ठभूमि में लौटता है।",
                  "Auto गरज असेल तेव्हाच विंडो उघडतो आणि नंतर बॅकग्राउंडला परत जातो."
                )}
              </div>
            </div>
            <select
              className="select"
              value={settings.browser_mode}
              onChange={(e) => void onSaveSettings({ browser_mode: e.target.value as BrowserMode })}
            >
              <option value="auto">Auto</option>
              <option value="hidden">Hidden</option>
              <option value="visible">Visible</option>
            </select>
          </div>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>{tr(lang, "Language", "भाषा", "भाषा")}</div>
            </div>
            <select
              className="select"
              value={settings.language}
              onChange={(e) => void onSaveSettings({ language: e.target.value as Language })}
            >
              <option value="en">English</option>
              <option value="hi">हिन्दी</option>
              <option value="mr">मराठी</option>
            </select>
          </div>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>{tr(lang, "Local-only mode", "लोकल-ओनली मोड", "फक्त-लोकल मोड")}</div>
              <div className="muted" style={{ fontSize: 12 }}>
                {tr(
                  lang,
                  "Blocks cloud model providers and allows only loopback Ollama or LM Studio.",
                  "चालू होने पर क्लाउड AI प्रदाता ब्लॉक रहते हैं।",
                  "सुरू असल्यास क्लाउड AI प्रदाते बंद राहतात."
                )}
              </div>
            </div>
            <input
              type="checkbox"
              checked={settings.local_only}
              onChange={(e) => void onSaveSettings({ local_only: e.target.checked })}
              aria-label="Local-only mode"
            />
          </div>
        </section>

        <section className="settings-section">
          <h2>{tr(lang, "System profile and demo workspace", "सिस्टम प्रोफ़ाइल और डेमो डेटा", "सिस्टम प्रोफाइल आणि डेमो डेटा")}</h2>
          {systemProfile ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 8, fontSize: 12 }}>
              <div className="mono">
                {systemProfile.os} {systemProfile.windows_release} · {systemProfile.architecture} ·{" "}
                {systemProfile.ram_total_gb} GB RAM ({systemProfile.ram_available_gb} GB free)
              </div>
              <div className="muted">
                Browsers: {systemProfile.browsers.map((b) => b.name).join(", ") || "none detected"} · Apps:{" "}
                {systemProfile.apps.join(", ") || "none detected"}
              </div>
              <div className="diff-box" style={{ marginTop: 0 }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
                  <span>
                    Suggested local model: <strong className="mono">{systemProfile.model_profile.suggested_local_model}</strong>
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm btn-quiet"
                    onClick={() =>
                      void onSaveSettings({
                        model: systemProfile.model_profile.suggested_local_model,
                      })
                    }
                  >
                    {tr(lang, "Use suggested model", "यह मॉडल चुनें", "हे मॉडेल निवडा")}
                  </button>
                </div>
                <div className="muted" style={{ marginTop: 4 }}>{systemProfile.model_profile.recommendation}</div>
              </div>
              <div className="folder-chip-list">
                {Object.entries(systemProfile.known_folders).map(([role, info]) => (
                  <div className="folder-chip mono" key={role}>
                    <span>{`{${role}}`} → {info.path}</span>
                    {info.onedrive_redirected && <span className="badge">OneDrive</span>}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="muted" style={{ fontSize: 12 }}>System profile unavailable.</div>
          )}

          <div className="field" style={{ marginTop: 6 }}>
            <label>{tr(lang, "Generate synthetic demo workspace", "सिंथेटिक डेमो फ़ाइलें बनाएँ", "कृत्रिम डेमो फाइल्स तयार करा")}</label>
            <div className="input-row">
              <input
                className="input mono"
                placeholder={settings.allowed_folders[0] || "Target folder inside allowed folders"}
                value={demoFolderInput}
                onChange={(e) => setDemoFolderInput(e.target.value)}
              />
              <button
                type="button"
                className="btn"
                onClick={() => {
                  const target = demoFolderInput.trim() || settings.allowed_folders[0] || "";
                  if (target) void onGenerateDemo(target, renamedDemo);
                }}
              >
                {tr(lang, "Generate demo", "डेमो डेटा बनाएँ", "डेमो तयार करा")}
              </button>
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 400 }}>
              <input
                type="checkbox"
                checked={renamedDemo}
                onChange={(e) => setRenamedDemo(e.target.checked)}
              />
              <span>
                {tr(
                  lang,
                  "Create renamed lab folder (CS2027_Lab_Submissions_Renamed)",
                  "बदले हुए नाम वाला लैब फ़ोल्डर बनाएँ (रैंडम लेआउट डेमो)",
                  "बदललेल्या नावाचा लॅब फोल्डर तयार करा (लेआउट डेमो)"
                )}
              </span>
            </label>
          </div>
        </section>

        <section className="settings-section">
          <h2>{tr(lang, "Maintenance", "रखरखाव", "देखभाल")}</h2>
          <div className="toolbar-group">
            <button type="button" className="btn btn-quiet" onClick={() => void onClearLogs()}>
              {tr(lang, "Clear logs", "लॉग साफ़ करें", "लॉग साफ करा")}
            </button>
            <button type="button" className="btn btn-danger" onClick={() => void onEmptyTrash()}>
              {tr(lang, "Empty trash", "ट्रैश खाली करें", "ट्रॅश रिकामा करा")}
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
