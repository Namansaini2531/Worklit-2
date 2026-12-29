import { useMemo, useState } from "react";
import { Download, Eye, Link2, Search } from "lucide-react";
import type { Language, TemplateSummary } from "../types";

interface GalleryViewProps {
  language: Language;
  templates: TemplateSummary[];
  onInstall: (templateId: string) => Promise<void>;
  onPreview: (templateId: string) => Promise<void>;
}

const CATEGORIES = [
  { id: "all", en: "All", hi: "सभी" },
  { id: "submission", en: "Submission", hi: "सबमिशन" },
  { id: "organization", en: "Organization", hi: "व्यवस्थित करें" },
  { id: "chained", en: "Chained", hi: "श्रृंखलाबद्ध" },
  { id: "study", en: "Study", hi: "अध्ययन" },
];

export function GalleryView({ language, templates, onInstall, onPreview }: GalleryViewProps) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const isHi = language === "hi";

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
          <h1 className="page-title">{isHi ? "गैलरी" : "Gallery"}</h1>
          <p className="page-subtitle">
            {isHi
              ? "पहले से सत्यापित स्थानीय वर्कफ़्लो — बिना API कुंजी के डेमो और चेनिंग तैयार।"
              : "Bundled local workflows ready to preview or install into My workflows."}
          </p>
        </div>
      </div>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 20 }}>
        <div style={{ position: "relative", width: 280, display: "flex", alignItems: "center" }}>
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

        <div className="toolbar-group" role="group" aria-label="Filter category">
          {CATEGORIES.map((cat) => (
            <button
              key={cat.id}
              type="button"
              className={`btn btn-sm ${category === cat.id ? "btn-primary" : "btn-quiet"}`}
              onClick={() => setCategory(cat.id)}
            >
              {isHi ? cat.hi : cat.en}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">
          {isHi ? "कोई मेल खाने वाला वर्कफ़्लो नहीं मिला।" : "No bundled workflows match your search."}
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
                      <Link2 size={12} strokeWidth={1.6} />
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
                    <Download size={14} strokeWidth={1.6} />
                    {isHi ? "इंस्टॉल करें" : "Install"}
                  </button>
                  <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onPreview(tpl.id)}>
                    <Eye size={14} strokeWidth={1.6} />
                    {isHi ? "प्रीव्यू" : "Preview"}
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
