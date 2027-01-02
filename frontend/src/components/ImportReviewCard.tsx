import { useState } from "react";
import { ShieldAlert } from "lucide-react";
import type { Language, StagedImportReview } from "../types";
import { formatRisk } from "./workflowLabels";
import { tr } from "../i18n";

interface ImportReviewCardProps {
  review: StagedImportReview;
  language: Language;
  allowedFolders: string[];
  onAccept: (bindings: Record<string, string>) => Promise<void>;
  onCancel: () => Promise<void>;
}

const SOURCE_LABELS: Record<string, { en: string; hi: string; mr: string }> = {
  known_folder: { en: "Known folder", hi: "ज्ञात फ़ोल्डर", mr: "ओळखीचा फोल्डर" },
  ranked_folder: { en: "Matched by files", hi: "फ़ाइलों से मिला", mr: "फाइल्सवरून जुळले" },
  fallback_allowed: { en: "Confirm folder", hi: "फ़ोल्डर की पुष्टि करें", mr: "फोल्डरची खात्री करा" },
  unbound: { en: "Not mapped yet", hi: "अभी मैप नहीं", mr: "अजून जोडलेले नाही" },
};

export function ImportReviewCard({
  review,
  language,
  allowedFolders,
  onAccept,
  onCancel,
}: ImportReviewCardProps) {
  const [bindings, setBindings] = useState<Record<string, string>>(() => {
    const init: Record<string, string> = {};
    for (const role of Object.keys(review.roles)) {
      init[role] = review.suggested_bindings[role] ?? allowedFolders[0] ?? "";
    }
    return init;
  });

  const perms = review.permissions;
  const adapt = review.machine_adaptation;

  return (
    <div className="approval-box" style={{ marginBottom: 20 }} role="region" aria-label="Import permission review">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
          <ShieldAlert size={18} strokeWidth={1.75} />
          <span>
            {tr(language, "Review package permissions:", "आयात अनुमति समीक्षा:", "पॅकेज परवानग्या तपासा:")} {review.manifest.name}
          </span>
          <span className="badge mono">v{review.manifest.version}</span>
        </div>
        <span className={`badge risk-${review.risk_summary.max_risk}`}>
          <span className="badge-dot" />
          {formatRisk(review.risk_summary.max_risk, language)}
        </span>
      </div>

      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {review.manifest.description}
      </p>

      <div className="diff-box" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <div>
          <strong>{tr(language, "Checksums and schema verified.", "चेकसम और स्कीमा सत्यापित।", "चेकसम आणि स्कीमा प्रमाणित.")}</strong>{" "}
          <span className="muted mono">
            {review.files.length} files · {review.risk_summary.step_count} steps · {review.risk_summary.approval_steps} approval gates
          </span>
        </div>
        <div className="mono" style={{ fontSize: 12 }}>
          Read: {perms.read_roles.join(", ") || "none"} · Write: {perms.write_roles.join(", ") || "none"} · Delete: {perms.delete_roles.join(", ") || "none"}
        </div>
        <div className="mono" style={{ fontSize: 12 }}>
          Domains: {perms.network_domains.join(", ") || "none"} · Actions: {perms.external_actions.join(", ") || "none"}
        </div>
      </div>

      {adapt && (
        <div className="diff-box" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
            <span style={{ fontWeight: 500, fontSize: 12 }}>
              {tr(
                language,
                "Deterministic PC adaptation (offline, zero AI — workflow.json unchanged)",
                "इस PC के लिए स्वचालित अनुकूलन (बिना AI — workflow.json सुरक्षित)",
                "या PC साठी स्वयंचलित जुळवणी (AI शिवाय — workflow.json अबाधित)"
              )}
            </span>
            <span className="badge mono">
              {adapt.system_summary.os} · {adapt.system_summary.ram_total_gb} GB RAM
            </span>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {adapt.compatibility.uses_browser && (
              <span className={`badge ${adapt.compatibility.edge_detected ? "status-ok" : "risk-high"}`}>
                {adapt.compatibility.edge_detected ? "Microsoft Edge ready" : "Edge not detected"}
              </span>
            )}
            {adapt.compatibility.uses_model && (
              <span className="badge mono">
                Local suggestion: {adapt.system_summary.suggested_local_model}
              </span>
            )}
            {adapt.needs_review_count > 0 && (
              <span className="badge risk-medium">
                {adapt.needs_review_count} role(s) need confirmation
              </span>
            )}
          </div>

          {adapt.warnings.map((warning) => (
            <div className="perm-alert" key={warning} style={{ marginTop: 0 }}>
              {warning}
            </div>
          ))}
        </div>
      )}

      {Object.keys(review.roles).length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ fontSize: 12, fontWeight: 500 }}>
            {tr(language, "Map package roles to folders on this PC:", "इस PC पर फ़ोल्डर मैप करें:", "या PC वरील फोल्डर्स जोडा:")}
          </div>
          {Object.entries(review.roles).map(([role, spec]) => {
            const res = adapt?.role_resolutions[role];
            const srcLabel = res ? SOURCE_LABELS[res.source] : null;
            return (
              <div className="field" key={role}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                  <label className="mono" style={{ margin: 0 }}>{`{${role}}`} — {spec.description}</label>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    {res?.onedrive_redirected && <span className="badge">OneDrive</span>}
                    {srcLabel && (
                      <span className={`badge ${res?.needs_confirmation ? "risk-medium" : "status-ok"}`}>
                        {tr(language, srcLabel.en, srcLabel.hi, srcLabel.mr)}
                        {res && res.source === "ranked_folder" ? ` (${Math.round(res.confidence * 100)}%)` : ""}
                      </span>
                    )}
                  </div>
                </div>
                <input
                  className="input mono"
                  value={bindings[role] ?? ""}
                  onChange={(e) => setBindings((prev) => ({ ...prev, [role]: e.target.value }))}
                  placeholder={allowedFolders[0] || "Select allowed folder on this PC"}
                />
                {res?.note && (
                  <div className="muted" style={{ fontSize: 11 }}>{res.note}</div>
                )}
                {res && res.candidates.length > 1 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {res.candidates.map((cand) => (
                      <button
                        key={cand.path}
                        type="button"
                        className={`btn btn-sm ${bindings[role] === cand.path ? "btn-primary" : "btn-quiet"}`}
                        onClick={() => setBindings((prev) => ({ ...prev, [role]: cand.path }))}
                      >
                        <span className="mono" style={{ fontSize: 11 }}>
                          {cand.path} ({Math.round(cand.score * 100)}%)
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="toolbar-group">
        <button type="button" className="btn btn-sm btn-primary" onClick={() => void onCancel()}>
          {tr(language, "Cancel (default)", "रद्द करें (डिफ़ॉल्ट)", "रद्द करा (डिफॉल्ट)")}
        </button>
        <button type="button" className="btn btn-sm btn-danger" onClick={() => void onAccept(bindings)}>
          {tr(language, "Accept permissions and install", "अनुमति स्वीकार कर इंस्टॉल करें", "परवानगी देऊन इंस्टॉल करा")}
        </button>
      </div>
    </div>
  );
}
