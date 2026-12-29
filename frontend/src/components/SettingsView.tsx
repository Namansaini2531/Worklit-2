import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { AppSettings, BrowserMode, Language, ProviderStatus, SystemProfile } from "../types";

interface SettingsViewProps {
  settings: AppSettings;
  providers: ProviderStatus[];
  systemProfile: SystemProfile | null;
  onSaveSettings: (patch: Partial<AppSettings>) => Promise<void>;
  onSaveKey: (provider: string, apiKey: string) => Promise<void>;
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
  onTestConnection,
  onGenerateDemo,
  onClearLogs,
  onEmptyTrash,
}: SettingsViewProps) {
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [folderInput, setFolderInput] = useState("");
  const [demoFolderInput, setDemoFolderInput] = useState("");
  const [renamedDemo, setRenamedDemo] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const isHi = settings.language === "hi";
  const currentProvider = providers.find((p) => p.provider === settings.provider);
  const isLocalProvider = currentProvider?.is_local ?? false;

  const handleSaveKey = async () => {
    if (!apiKeyInput.trim()) return;
    await onSaveKey(settings.provider, apiKeyInput.trim());
    setApiKeyInput(""); // Never keep key in UI state after saving.
  };

  const handleAddFolder = async () => {
    const cleaned = folderInput.trim();
    if (!cleaned || settings.allowed_folders.includes(cleaned)) return;
    await onSaveSettings({ allowed_folders: [...settings.allowed_folders, cleaned] });
    setFolderInput("");
  };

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
          <h2>{isHi ? "AI प्रदाता" : "AI provider"}</h2>

          <div className="field">
            <label>{isHi ? "प्रदाता चुनें" : "Provider"}</label>
            <select
              className="select"
              value={settings.provider}
              onChange={(e) => {
                const next = e.target.value;
                const match = providers.find((p) => p.provider === next);
                void onSaveSettings({ provider: next, model: match?.default_model ?? settings.model });
              }}
            >
              {["gemini", "groq", "openrouter", "ollama", "lmstudio"].map((p) => (
                <option key={p} value={p}>
                  {PROVIDER_LABELS[p]}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>{isHi ? "मॉडल का नाम" : "Model name"}</label>
            <input
              className="input mono"
              value={settings.model}
              onChange={(e) => void onSaveSettings({ model: e.target.value })}
            />
          </div>

          {!isLocalProvider && (
            <div className="field">
              <label>
                {isHi ? "API कुंजी" : "API key"}{" "}
                <span className="muted">
                  ({currentProvider?.has_api_key ? "saved in Credential Manager" : "not set"})
                </span>
              </label>
              <div className="input-row">
                <input
                  className="input mono"
                  type="password"
                  placeholder="Enter key to save securely"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                />
                <button type="button" className="btn" onClick={() => void handleSaveKey()}>
                  {isHi ? "सहेजें" : "Save key"}
                </button>
              </div>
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
          <h2>{isHi ? "अनुमत फ़ोल्डर" : "Allowed folders"}</h2>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>
            {isHi
              ? "वर्कफ़्लो केवल इन्हीं फ़ोल्डरों के भीतर फ़ाइलों को पढ़ या बदल सकते हैं।"
              : "Worklit's path sandbox refuses any path or symlink escaping these folders."}
          </p>
          <div className="input-row">
            <input
              className="input mono"
              placeholder="C:\\Users\\you\\Documents\\WorklitDemo"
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
