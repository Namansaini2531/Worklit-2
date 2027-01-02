import { useEffect, useMemo, useState } from "react";
import {
  ChevronsUpDown,
  Download,
  Eye,
  Layers,
  Link2,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import type { Language, TemplateSummary } from "../types";
import { tr } from "../i18n";
import { formatRisk } from "./workflowLabels";

interface GalleryViewProps {
  language: Language;
  templates: TemplateSummary[];
  installedIds: string[];
  onInstall: (templateId: string) => Promise<void>;
  onPreview: (templateId: string) => Promise<void>;
}

type SortKey = "default" | "name" | "steps" | "risk";

const RISK_RANK: Record<string, number> = {
  low: 0,
  medium: 1,
  high: 2,
  critical: 3,
};

export function GalleryView({
  language,
  templates,
  installedIds,
  onInstall,
  onPreview,
}: GalleryViewProps) {
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("default");
  const [selected, setSelected] = useState<TemplateSummary | null>(null);

  const installedSet = useMemo(() => new Set(installedIds), [installedIds]);

  useEffect(() => {
    if (!selected) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = templates.filter((tpl) => {
      if (!q) return true;
      return (
        tpl.name.toLowerCase().includes(q) ||
        tpl.description.toLowerCase().includes(q) ||
        tpl.permissions.external_actions.some((a) => a.toLowerCase().includes(q)) ||
        tpl.permissions.chain_workflows.some((c) => c.toLowerCase().includes(q))
      );
    });
    if (sortBy === "name") {
      return [...list].sort((a, b) => a.name.localeCompare(b.name));
    }
    if (sortBy === "steps") {
      return [...list].sort((a, b) => b.risk_summary.step_count - a.risk_summary.step_count);
    }
    if (sortBy === "risk") {
      return [...list].sort(
        (a, b) => (RISK_RANK[a.risk_summary.max_risk] ?? 0) - (RISK_RANK[b.risk_summary.max_risk] ?? 0)
      );
    }
    return list;
  }, [query, sortBy, templates]);

  return (
    <div className="page-scroll">
      <div className="gallery-toolbar">
        <div className="gallery-search-box">
          <Search size={17} strokeWidth={1.75} className="gallery-search-icon" aria-hidden="true" />
          <input
            className="gallery-search-input"
            placeholder={tr(
              language,
              "Search workflows...",
              "वर्कफ़्लो खोजें...",
              "वर्कफ्लो शोधा..."
            )}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label={tr(language, "Search workflows", "वर्कफ़्लो खोजें", "वर्कफ्लो शोधा")}
          />
        </div>

        <div
          className="gallery-sort-wrap"
          title={tr(language, "Sort workflows", "क्रम बदलें", "क्रम बदला")}
        >
          <ChevronsUpDown size={16} strokeWidth={1.75} aria-hidden="true" />
          <select
            className="gallery-sort-select"
            aria-label={tr(language, "Sort workflows", "क्रम बदलें", "क्रम बदला")}
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortKey)}
          >
            <option value="default">{tr(language, "Default order", "डिफ़ॉल्ट क्रम", "डिफॉल्ट क्रम")}</option>
            <option value="name">{tr(language, "Name (A–Z)", "नाम (A–Z)", "नाव (A–Z)")}</option>
            <option value="steps">{tr(language, "Most steps", "अधिक चरण", "जास्त टप्पे")}</option>
            <option value="risk">{tr(language, "Least access first", "कम पहुँच पहले", "कमी प्रवेश आधी")}</option>
          </select>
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
        <div className="gallery-grid">
          {filtered.map((tpl) => {
            const isInstalled = installedSet.has(tpl.id);
            const isChained = tpl.permissions.chain_workflows.length > 0;
            const risk = tpl.risk_summary.max_risk;
            return (
              <article className="gallery-card" key={tpl.id}>
                {isInstalled && (
                  <span className="gallery-ribbon">
                    {tr(language, "Installed", "इंस्टॉल है", "इंस्टॉल आहे")}
                  </span>
                )}

                <h2 className={`gallery-card-title ${isInstalled ? "has-ribbon" : ""}`}>
                  {tpl.name}
                </h2>
                <p className="gallery-card-desc">{tpl.description}</p>

                <div className="gallery-card-footer">
                  <button
                    type="button"
                    className="gallery-details-btn"
                    onClick={() => setSelected(tpl)}
                  >
                    {tr(language, "Details", "विवरण", "तपशील")}
                  </button>

                  <div className="gallery-meta">
                    <span className="gallery-meta-item" title={tr(language, "Steps", "चरण", "टप्पे")}>
                      <Layers size={14} strokeWidth={1.75} aria-hidden="true" />
                      <span>
                        {tpl.risk_summary.step_count}{" "}
                        {tr(language, "steps", "चरण", "टप्पे")}
                      </span>
                    </span>
                    <span className="gallery-meta-sep" aria-hidden="true" />
                    <span className={`gallery-meta-item gallery-risk-text risk-ink-${risk}`}>
                      {isChained && <Link2 size={13} strokeWidth={1.75} aria-hidden="true" />}
                      <span className="badge-dot" />
                      <span>{formatRisk(risk, language)}</span>
                    </span>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {selected && (
        <div
          className="gallery-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="gallery-detail-title"
          onClick={() => setSelected(null)}
        >
          <div className="gallery-modal" onClick={(e) => e.stopPropagation()}>
            <div className="gallery-modal-head">
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", minWidth: 0 }}>
                <h2 id="gallery-detail-title" className="plan-title">
                  {selected.name}
                </h2>
                <span className="muted mono" style={{ fontSize: 12 }}>
                  v{selected.version}
                </span>
                <span className={`badge risk-${selected.risk_summary.max_risk}`}>
                  <span className="badge-dot" />
                  {formatRisk(selected.risk_summary.max_risk, language)}
                </span>
              </div>
              <button
                type="button"
                className="navbar-icon-btn"
                onClick={() => setSelected(null)}
                aria-label={tr(language, "Close", "बंद करें", "बंद करा")}
              >
                <X size={16} strokeWidth={1.75} />
              </button>
            </div>

            <p className="card-desc" style={{ fontSize: 14, lineHeight: 1.55 }}>
              {selected.description}
            </p>

            <div className="gallery-detail-stats">
              <span className="badge">
                <Layers size={14} strokeWidth={1.75} />
                {selected.risk_summary.step_count} {tr(language, "steps", "चरण", "टप्पे")}
              </span>
              <span className="badge">
                <ShieldAlert size={14} strokeWidth={1.75} />
                {selected.risk_summary.approval_steps}{" "}
                {tr(language, "approval gates", "अनुमति चरण", "परवानगी टप्पे")}
              </span>
              {selected.permissions.chain_workflows.length > 0 && (
                <span className="badge">
                  <Link2 size={14} strokeWidth={1.75} />
                  {tr(language, "Chained workflow", "श्रृंखलाबद्ध वर्कफ़्लो", "साखळी वर्कफ्लो")}
                </span>
              )}
            </div>

            <div className="diff-box" style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 0 }}>
              <div style={{ fontSize: 12, fontWeight: 500 }}>
                {tr(language, "Permissions declared", "घोषित अनुमतियाँ", "जाहीर केलेल्या परवानग्या")}
              </div>
              <div className="muted" style={{ fontSize: 12 }}>
                {tr(language, "Read", "पढ़ना", "वाचन")}:{" "}
                <span className="mono">{selected.permissions.read_roles.join(", ") || "none"}</span>
                {" · "}
                {tr(language, "Write", "लिखना", "लेखन")}:{" "}
                <span className="mono">{selected.permissions.write_roles.join(", ") || "none"}</span>
              </div>
              {(selected.allowed_domains.length > 0 || selected.permissions.external_actions.length > 0) && (
                <div className="muted" style={{ fontSize: 12 }}>
                  {tr(language, "Websites", "वेबसाइट", "वेबसाइट्स")}:{" "}
                  <span className="mono">{selected.allowed_domains.join(", ") || "none"}</span>
                  {" · "}
                  {tr(language, "Actions", "क्रियाएँ", "क्रिया")}:{" "}
                  <span className="mono">{selected.permissions.external_actions.join(", ") || "none"}</span>
                </div>
              )}
            </div>

            <div className="toolbar-group" style={{ justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  const id = selected.id;
                  setSelected(null);
                  void onPreview(id);
                }}
              >
                <Eye size={16} strokeWidth={1.75} />
                {tr(language, "Preview", "प्रीव्यू", "प्रीव्यू")}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  const id = selected.id;
                  setSelected(null);
                  void onInstall(id);
                }}
              >
                <Download size={16} strokeWidth={1.75} />
                {installedSet.has(selected.id)
                  ? tr(language, "Reinstall", "फिर इंस्टॉल करें", "पुन्हा इंस्टॉल करा")
                  : tr(language, "Install", "इंस्टॉल करें", "इंस्टॉल करा")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
