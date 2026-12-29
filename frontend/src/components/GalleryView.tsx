import { useMemo, useState } from "react";
import { Download, Search } from "lucide-react";
import type { Language, TemplateSummary } from "../types";

interface GalleryViewProps {
  language: Language;
  templates: TemplateSummary[];
  onInstall: (templateId: string) => Promise<void>;
}

export function GalleryView({ language, templates, onInstall }: GalleryViewProps) {
  const [query, setQuery] = useState("");
  const isHi = language === "hi";

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return templates;
    return templates.filter(
      (tpl) =>
        tpl.name.toLowerCase().includes(q) ||
        tpl.description.toLowerCase().includes(q) ||
        tpl.permissions.external_actions.some((a) => a.toLowerCase().includes(q))
    );
  }, [query, templates]);

  return (
    <div className="page-scroll">
      <div className="page-header">
        <div>
          <h1 className="page-title">{isHi ? "गैलरी" : "Gallery"}</h1>
          <p className="page-subtitle">
            {isHi
              ? "पहले से सत्यापित स्थानीय वर्कफ़्लो — बिना API कुंजी के डेमो तैयार।"
              : "Bundled local workflows ready to install into My workflows."}
          </p>
        </div>
      </div>

      <div className="input-row" style={{ maxWidth: 380, marginBottom: 20 }}>
        <div style={{ position: "relative", flex: 1, display: "flex", alignItems: "center" }}>
          <Search
            size={15}
            strokeWidth={1.6}
            style={{ position: "absolute", left: 12, color: "var(--ink-muted)" }}
          />
          <input
            className="input"
            style={{ width: "100%", paddingLeft: 36 }}
            placeholder={isHi ? "खोजें" : "Search"}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      <div className="card-grid">
        {filtered.map((tpl) => (
          <div className="card" key={tpl.id}>
            <div className="card-title-row">
              <h2 className="card-title">{tpl.name}</h2>
              <span className={`badge risk-${tpl.risk_summary.max_risk}`}>
                <span className="badge-dot" />
                {tpl.risk_summary.max_risk}
              </span>
            </div>
            <p className="card-desc">{tpl.description}</p>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              <span className="badge mono">{tpl.risk_summary.step_count} steps</span>
              <span className="badge mono">{tpl.risk_summary.approval_steps} approvals</span>
              {tpl.allowed_domains.map((d) => (
                <span key={d} className="badge mono">
                  {d}
                </span>
              ))}
              {tpl.permissions.external_actions.map((a) => (
                <span key={a} className="badge">
                  {a}
                </span>
              ))}
            </div>
            <div className="card-actions">
              <button type="button" className="btn btn-sm btn-primary" onClick={() => void onInstall(tpl.id)}>
                <Download size={14} strokeWidth={1.6} />
                {isHi ? "इंस्टॉल करें" : "Install"}
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
