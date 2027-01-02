import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, CheckCircle2, Plus, RefreshCw, Trash2 } from "lucide-react";
import type {
  AppSettings,
  BrowserMode,
  DiscoveredModel,
  Language,
  ModelRoute,
  ProviderStatus,
  SystemProfile,
} from "../types";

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

  const isHi = settings.language === "hi";
  const currentProvider = providers.find((p) => p.provider === settings.provider);
  const isLocalProvider = currentProvider?.is_local ?? false;
  const availableModels = modelsByProvider[settings.provider] ?? [];
  const routes: ModelRoute[] =
    settings.model_routes && settings.model_routes.length > 0
      ? settings.model_routes
      : [{ provider: settings.provider, model: settings.model, base_url: settings.base_url }];

  const fetchModelsFor = async (provider: string, baseUrl = "") => {
    setLoadingModels(true);
    setModelsStatus(isHi ? "मॉडल सूची लोड हो रही है..." : "Fetching models from provider...");
    try {
      const res = await onListModels(provider, baseUrl);
      if (res.ok) {
        setModelsByProvider((prev) => ({ ...prev, [provider]: res.models }));
      }
      setModelsStatus(isHi ? res.message_hi : res.message_en);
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
      isHi
        ? "Windows Credential Manager में सुरक्षित रूप से सहेजी गई।"
        : "Saved securely in Windows Credential Manager."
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
        <div>
          <h1 className="page-title">{isHi ? "सेटिंग्स" : "Settings"}</h1>
          <p className="page-subtitle">
            {isHi
              ? "API कुंजियाँ केवल Windows Credential Manager में सुरक्षित रखी जाती हैं।"
              : "API keys are stored in Windows Credential Manager and never returned to this interface."}
          </p>
        </div>
      </div>

      <div className="settings-grid">
        <section className="settings-section">
          <h2>{isHi ? "AI प्रदाता और मॉडल चयन" : "AI provider and models"}</h2>

          <div className="field">
            <label>{isHi ? "प्रदाता चुनें" : "Provider"}</label>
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
                    ? isHi ? " · कुंजी सहेजी गई" : " · key saved"
                    : isHi ? " · कुंजी नहीं" : " · no key";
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
                <label style={{ margin: 0 }}>{isHi ? "API कुंजी" : "API key"}</label>
                {currentProvider?.has_api_key ? (
                  <span className="badge status-ok">
                    <CheckCircle2 size={12} strokeWidth={1.8} />
                    {isHi ? "Credential Manager में सहेजी गई" : "Saved in Credential Manager"}
                  </span>
                ) : (
                  <span className="badge risk-medium">
                    <span className="badge-dot" />
                    {isHi ? "सेट नहीं है" : "Not set"}
                  </span>
                )}
              </div>
              <div className="input-row">
                <input
                  className="input mono"
                  type="password"
                  placeholder={
                    currentProvider?.has_api_key
                      ? isHi
                        ? "•••••••••••• (बदलने के लिए नई कुंजी पेस्ट करें)"
                        : "•••••••••••• (paste a new key to replace)"
                      : isHi
                        ? "सुरक्षित रूप से सहेजने के लिए कुंजी दर्ज करें"
                        : "Enter key to save securely"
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
                    ? isHi ? "कुंजी बदलें" : "Replace key"
                    : isHi ? "कुंजी सहेजें" : "Save key"}
                </button>
              </div>
              {keyFeedback && (
                <div style={{ fontSize: 12, color: "var(--ok)" }}>{keyFeedback}</div>
              )}
            </div>
          )}

          {isLocalProvider && (
            <div className="field">
              <label>{isHi ? "लोकल बेस URL (वैकल्पिक)" : "Local endpoint URL (optional)"}</label>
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
              {isHi ? "उपलब्ध मॉडल (API से)" : "Primary model"}{" "}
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
                <RefreshCw size={14} strokeWidth={1.6} />
                {isHi ? "लोड करें" : "Fetch models"}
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
              {isHi ? "कनेक्शन जाँचें" : "Test connection"}
            </button>
            {testResult && <span className="secondary" style={{ fontSize: 12 }}>{testResult}</span>}
          </div>
        </section>

        <section className="settings-section">
          <h2>{isHi ? "मॉडल प्राथमिकता और फ़ॉलबैक क्रम" : "Model priority and fallback order"}</h2>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>
            {isHi
              ? "प्राथमिक मॉडल दर-सीमा (429), टाइमआउट या ऑफ़लाइन होने पर Worklet क्रम से अगले फ़ॉलबैक मॉडल पर स्विच करता है।"
              : "Requests try routes top-to-bottom. On rate limit (429), outage, or missing key, Worklet falls back to the next route automatically."}
          </p>

          <div className="folder-chip-list">
            {routes.map((route, idx) => {
              const routeKey = `${route.provider}:${route.model}:${idx}`;
              const resultText = routeTestResults[routeKey];
              return (
                <div className="step-row" key={routeKey} style={{ gridTemplateColumns: "auto minmax(0, 1fr) auto", alignItems: "center" }}>
                  <span className={`badge ${idx === 0 ? "status-ok" : ""}`}>
                    {idx === 0 ? (isHi ? "प्राथमिक" : "Primary") : `Fallback ${idx}`}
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
                      <ArrowUp size={13} strokeWidth={1.6} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-quiet"
                      title="Move down (lower priority)"
                      disabled={idx === routes.length - 1}
                      onClick={() => void handleMoveRoute(idx, 1)}
                    >
                      <ArrowDown size={13} strokeWidth={1.6} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      title="Remove route"
                      disabled={routes.length <= 1}
                      onClick={() => void handleRemoveRoute(idx)}
                    >
                      <Trash2 size={13} strokeWidth={1.6} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="field">
            <label>{isHi ? "फ़ॉलबैक मॉडल जोड़ें" : "Add fallback model"}</label>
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
                <Plus size={14} strokeWidth={1.6} />
                {isHi ? "जोड़ें" : "Add fallback"}
              </button>
            </div>
          </div>
        </section>

        <section className="settings-section">
          <h2>{isHi ? "अनुमत फ़ोल्डर" : "Allowed folders"}</h2>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>
            {isHi
              ? "वर्कफ़्लो केवल इन्हीं फ़ोल्डरों के भीतर फ़ाइलों को पढ़ या बदल सकते हैं।"
              : "Worklet's path sandbox refuses any path or symlink escaping these folders."}
          </p>
          <div className="input-row">
            <input
              className="input mono"
              placeholder="C:\\Users\\you\\Documents\\WorkletDemo"
              value={folderInput}
              onChange={(e) => setFolderInput(e.target.value)}
            />
            <button type="button" className="btn" onClick={() => void handleAddFolder()}>
              <Plus size={14} strokeWidth={1.6} />
              {isHi ? "जोड़ें" : "Add"}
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
                    <Trash2 size={13} strokeWidth={1.6} />
                  </button>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="settings-section">
          <h2>{isHi ? "ब्राउज़र, भाषा और गोपनीयता" : "Browser, language, and privacy"}</h2>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>{isHi ? "ब्राउज़र मोड" : "Browser mode"}</div>
              <div className="muted" style={{ fontSize: 12 }}>
                {isHi
                  ? "Auto ज़रूरत पर विंडो खोलता है और फिर पृष्ठभूमि में लौटता है।"
                  : "Auto runs headless and opens Edge visibly only when a human check or Watch requires it."}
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
              <div style={{ fontWeight: 500 }}>{isHi ? "भाषा" : "Language"}</div>
            </div>
            <select
              className="select"
              value={settings.language}
              onChange={(e) => void onSaveSettings({ language: e.target.value as Language })}
            >
              <option value="en">English</option>
              <option value="hi">हिन्दी</option>
            </select>
          </div>

          <div className="switch-row">
            <div>
              <div style={{ fontWeight: 500 }}>{isHi ? "लोकल-ओनली मोड" : "Local-only mode"}</div>
              <div className="muted" style={{ fontSize: 12 }}>
                {isHi
                  ? "चालू होने पर क्लाउड AI प्रदाता ब्लॉक रहते हैं।"
                  : "Blocks cloud model providers and allows only loopback Ollama or LM Studio."}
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
          <h2>{isHi ? "सिस्टम प्रोफ़ाइल और डेमो डेटा" : "System profile and demo workspace"}</h2>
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
                    {isHi ? "यह मॉडल चुनें" : "Use suggested model"}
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
            <label>{isHi ? "सिंथेटिक डेमो फ़ाइलें बनाएँ" : "Generate synthetic demo workspace"}</label>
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
                {isHi ? "डेमो डेटा बनाएँ" : "Generate demo"}
              </button>
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 400 }}>
              <input
                type="checkbox"
                checked={renamedDemo}
                onChange={(e) => setRenamedDemo(e.target.checked)}
              />
              <span>
                {isHi
                  ? "बदले हुए नाम वाला लैब फ़ोल्डर बनाएँ (रैंडम लेआउट डेमो)"
                  : "Create renamed lab folder (CS2027_Lab_Submissions_Renamed)"}
              </span>
            </label>
          </div>
        </section>

        <section className="settings-section">
          <h2>{isHi ? "रखरखाव" : "Maintenance"}</h2>
          <div className="toolbar-group">
            <button type="button" className="btn btn-quiet" onClick={() => void onClearLogs()}>
              {isHi ? "लॉग साफ़ करें" : "Clear logs"}
            </button>
            <button type="button" className="btn btn-danger" onClick={() => void onEmptyTrash()}>
              {isHi ? "ट्रैश खाली करें" : "Empty trash"}
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
