import { useMemo, useState } from "react";
import { Download, Eye, Link2, Search } from "lucide-react";
import type { Language, TemplateSummary } from "../types";
import { tr } from "../i18n";

interface GalleryViewProps {
  language: Language;
  templates: TemplateSummary[];
  onInstall: (templateId: string) => Promise<void>;
  onPreview: (templateId: string) => Promise<void>;
}

const CATEGORIES = [
  { id: "all", en: "All", hi: "सभी", mr: "सर्व" },
  { id: "submission", en: "Submission", hi: "सबमिशन", mr: "सबमिशन" },
  { id: "organization", en: "Organization", hi: "व्यवस्थित करें", mr: "व्यवस्थापन" },
  { id: "chained", en: "Chained", hi: "श्रृंखलाबद्ध", mr: "साखळी" },
  { id: "study", en: "Study", hi: "अध्ययन", mr: "अभ्यास" },
];

export function GalleryView({ language, templates, onInstall, onPreview }: GalleryViewProps) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return templates.filter((tpl) => {
      if (category !== "all" && (tpl.category ?? "general") !== category) return false;
      if (!q) return true;
      return (
        tpl.name.toLowerCase().includes(q) ||
        tpl.description.toLowerCase().includes(q) ||
        tpl.permissions.external_actions.some((a) => a.toLowerCase().includes(q)) ||
        tpl.permissions.chain_workflows.some((c) => c.toLowerCase().includes(q))
      );
    });
  }, [query, category, templates]);

  return (
    <div className="page-scroll">
      <div className="page-header">
        <div>
          <h1 className="page-title">{tr(language, "Gallery", "गैलरी", "गॅलरी")}</h1>
          <p className="page-subtitle">
            {tr(
              language,
              "Bundled local workflows ready to preview or install into My workflows.",
              "पहले से सत्यापित स्थानीय वर्कफ़्लो — बिना API कुंजी के डेमो और चेनिंग तैयार।",
              "पूर्व-प्रमाणित स्थानिक वर्कफ्लो — प्रीव्यू करा किंवा माझे वर्कफ्लो मध्ये इंस्टॉल करा."
            )}
          </p>
        </div>
      </div>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 20 }}>
        <div style={{ position: "relative", width: 280, display: "flex", alignItems: "center" }}>
          <Search
            size={17}
            strokeWidth={1.75}
            style={{ position: "absolute", left: 12, color: "var(--ink-muted)" }}
          />
          <input
            className="input"
            style={{ width: "100%", paddingLeft: 38 }}
            placeholder={tr(language, "Search", "खोजें", "शोधा")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="toolbar-group" role="group" aria-label="Filter category">
          {CATEGORIES.map((cat) => (
            <button
              key={cat.id}
              type="button"
              className={`btn btn-sm ${category === cat.id ? "btn-primary" : "btn-quiet"}`}
              onClick={() => setCategory(cat.id)}
            >
              {tr(language, cat.en, cat.hi, cat.mr)}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">
          {tr(
            language,
            "No bundled workflows match your search.",
            "कोई मेल खाने वाला वर्कफ़्लो नहीं मिला।",
            "तुमच्या शोधाशी जुळणारे कोणतेही वर्कफ्लो सापडले नाहीत."
          )}
        </div>
      ) : (
        <div className="card-grid">
          {filtered.map((tpl) => {
            const isChained = tpl.permissions.chain_workflows.length > 0;
            return (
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
                  {isChained && (
                    <span className="badge">
                      <Link2 size={14} strokeWidth={1.75} />
                      chained
                    </span>
                  )}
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
                    <Download size={16} strokeWidth={1.75} />
                    {tr(language, "Install", "इंस्टॉल करें", "इंस्टॉल करा")}
                  </button>
                  <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onPreview(tpl.id)}>
                    <Eye size={16} strokeWidth={1.75} />
                    {tr(language, "Preview", "प्रीव्यू", "प्रीव्यू")}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
