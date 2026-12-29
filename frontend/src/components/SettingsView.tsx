import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { AppSettings, BrowserMode, Language, ProviderStatus } from "../types";

interface SettingsViewProps {
  settings: AppSettings;
  providers: ProviderStatus[];
  onSaveSettings: (patch: Partial<AppSettings>) => Promise<void>;
  onSaveKey: (provider: string, apiKey: string) => Promise<void>;
  onTestConnection: (provider: string, model: string, baseUrl: string) => Promise<string>;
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
  onSaveSettings,
  onSaveKey,
  onTestConnection,
  onClearLogs,
  onEmptyTrash,
}: SettingsViewProps) {
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [folderInput, setFolderInput] = useState("");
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
