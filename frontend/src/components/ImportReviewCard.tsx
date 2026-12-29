import { useState } from "react";
import { ShieldAlert } from "lucide-react";
import type { Language, StagedImportReview } from "../types";

interface ImportReviewCardProps {
  review: StagedImportReview;
  language: Language;
  allowedFolders: string[];
  onAccept: (bindings: Record<string, string>) => Promise<void>;
  onCancel: () => Promise<void>;
}

export function ImportReviewCard({
  review,
  language,
  allowedFolders,
  onAccept,
  onCancel,
}: ImportReviewCardProps) {
  const isHi = language === "hi";
  const [bindings, setBindings] = useState<Record<string, string>>(() => {
    const init: Record<string, string> = {};
    for (const role of Object.keys(review.roles)) {
      init[role] = review.suggested_bindings[role] || allowedFolders[0] || "";
    }
    return init;
  });

  const perms = review.permissions;

  return (
    <div className="approval-box" style={{ marginBottom: 20 }} role="region" aria-label="Import permission review">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
          <ShieldAlert size={16} strokeWidth={1.6} />
          <span>
            {isHi ? "आयात अनुमति समीक्षा:" : "Review package permissions:"} {review.manifest.name}
          </span>
          <span className="badge mono">v{review.manifest.version}</span>
        </div>
        <span className={`badge risk-${review.risk_summary.max_risk}`}>
          <span className="badge-dot" />
          {review.risk_summary.max_risk}
        </span>
      </div>

      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {review.manifest.description}
      </p>

      <div className="diff-box" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <div>
          <strong>{isHi ? "चेकसम और स्कीमा सत्यापित।" : "Checksums and schema verified."}</strong>{" "}
          <span className="muted mono">{review.files.length} files · {review.risk_summary.step_count} steps · {review.risk_summary.approval_steps} approval gates</span>
        </div>
        <div className="mono" style={{ fontSize: 12 }}>
          Read: {perms.read_roles.join(", ") || "none"} · Write: {perms.write_roles.join(", ") || "none"} · Delete: {perms.delete_roles.join(", ") || "none"}
        </div>
        <div className="mono" style={{ fontSize: 12 }}>
          Domains: {perms.network_domains.join(", ") || "none"} · Actions: {perms.external_actions.join(", ") || "none"}
        </div>
      </div>

      {Object.keys(review.roles).length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ fontSize: 12, fontWeight: 500 }}>
            {isHi ? "इस PC पर फ़ोल्डर मैप करें:" : "Map package roles to folders on this PC:"}
          </div>
          {Object.entries(review.roles).map(([role, spec]) => (
            <div className="field" key={role}>
              <label className="mono">{`{${role}}`} — {spec.description}</label>
              <input
                className="input mono"
                value={bindings[role] ?? ""}
                onChange={(e) => setBindings((prev) => ({ ...prev, [role]: e.target.value }))}
                placeholder={allowedFolders[0] || "Select allowed folder on this PC"}
              />
            </div>
          ))}
        </div>
      )}

      <div className="toolbar-group">
        <button type="button" className="btn btn-sm btn-primary" onClick={() => void onCancel()}>
          {isHi ? "रद्द करें (डिफ़ॉल्ट)" : "Cancel (default)"}
        </button>
        <button type="button" className="btn btn-sm btn-danger" onClick={() => void onAccept(bindings)}>
          {isHi ? "अनुमति स्वीकार कर इंस्टॉल करें" : "Accept permissions and install"}
        </button>
      </div>
    </div>
  );
}
