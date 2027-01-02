import type { Language, WorkflowPermissions, WorkflowStep } from "../types";
import { tr } from "../i18n";

interface StepCopy {
  en: string;
  hi: string;
  mr: string;
}

const STEP_TITLES: Record<string, StepCopy> = {
  scan_folder: { en: "Scan folder", hi: "फ़ोल्डर स्कैन करें", mr: "फोल्डर स्कॅन करा" },
  find_files: { en: "Find matching files", hi: "मिलती फ़ाइलें खोजें", mr: "जुळणाऱ्या फाइल्स शोधा" },
  read_snippet: { en: "Read file preview", hi: "फ़ाइल का छोटा हिस्सा पढ़ें", mr: "फाइलचा लहान भाग वाचा" },
  check_rubric: { en: "Check checklist", hi: "चेकलिस्ट जाँचें", mr: "चेकलिस्ट तपासा" },
  classify: { en: "Group files with AI", hi: "AI से फ़ाइलें वर्गीकृत करें", mr: "AI ने फाइल्स विभागा" },
  summarise: { en: "Summarize with AI", hi: "AI से सारांश बनाएँ", mr: "AI ने सारांश तयार करा" },
  rename_copy: { en: "Copy and rename files", hi: "कॉपी कर नाम बदलें", mr: "कॉपी करून नाव बदला" },
  move: { en: "Move files", hi: "फ़ाइलें स्थानांतरित करें", mr: "फाइल्स हलवा" },
  zip: { en: "Create zip archive", hi: "ज़िप फ़ाइल बनाएँ", mr: "झिप फाइल तयार करा" },
  write_report: { en: "Write summary report", hi: "रिपोर्ट लिखें", mr: "अहवाल लिहा" },
  browser_goto: { en: "Open webpage", hi: "वेबपेज खोलें", mr: "वेबपृष्ठ उघडा" },
  browser_click: { en: "Click on page", hi: "पेज पर क्लिक करें", mr: "पृष्ठावर क्लिक करा" },
  browser_fill: { en: "Fill form field", hi: "फ़ॉर्म भरें", mr: "फॉर्म भरा" },
  browser_upload: { en: "Upload file", hi: "फ़ाइल अपलोड करें", mr: "फाइल अपलोड करा" },
  browser_download: { en: "Download file", hi: "फ़ाइल डाउनलोड करें", mr: "फाइल डाउनलोड करा" },
  browser_verify: { en: "Check page result", hi: "पेज का परिणाम जाँचें", mr: "पृष्ठाचा निकाल तपासा" },
  approval: { en: "Ask your approval", hi: "आपकी अनुमति लें", mr: "तुमची परवानगी घ्या" },
  run_workflow: { en: "Run another workflow", hi: "दूसरा वर्कफ़्लो चलाएँ", mr: "दुसरा वर्कफ्लो चालवा" },
};

function humanizeToken(raw: string): string {
  return raw
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^\w/, (c) => c.toUpperCase());
}

export function stepTitle(step: WorkflowStep, language: Language): string {
  if (step.label && step.label.trim()) return step.label.trim();
  const entry = STEP_TITLES[step.type];
  if (entry) return tr(language, entry.en, entry.hi, entry.mr);
  return humanizeToken(step.type);
}

export function stepTypeLabel(stepType: string, language: Language): string {
  const entry = STEP_TITLES[stepType];
  if (entry) return tr(language, entry.en, entry.hi, entry.mr);
  return humanizeToken(stepType);
}

function asString(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

export function describeStep(step: WorkflowStep, language: Language): string {
  if (step.description && step.description.trim()) {
    return step.description.trim();
  }
  const p = step.params ?? {};
  const folder = asString(p.folder) || asString(p.src_folder) || asString(p.src_dir);
  const dst = asString(p.dst_path) || asString(p.dst_zip) || asString(p.dst_folder) || asString(p.target_dir);
  const url = asString(p.url);
  const prompt = asString(p.prompt);
  const wf = asString(p.workflow_id) || asString(p.target_workflow);

  switch (step.type) {
    case "scan_folder":
      return folder
        ? tr(
            language,
            `Lists files inside ${folder}`,
            `${folder} की फ़ाइलें और फ़ोल्डर देखेगा`,
            `${folder} मधील फाइल्स आणि फोल्डर पाहील`
          )
        : tr(
            language,
            "Lists files in the selected folder",
            "चुने गए फ़ोल्डर की फ़ाइलें देखेगा",
            "निवडलेल्या फोल्डरमधील फाइल्स पाहील"
          );
    case "find_files":
      return folder
        ? tr(
            language,
            `Searches ${folder} for matching files`,
            `${folder} में ज़रूरी फ़ाइलें खोजेगा`,
            `${folder} मध्ये आवश्यक फाइल्स शोधेल`
          )
        : tr(
            language,
            "Searches for matching files",
            "मिलने वाली फ़ाइलें खोजेगा",
            "जुळणाऱ्या फाइल्स शोधेल"
          );
    case "read_snippet":
      return tr(
        language,
        "Reads a short preview safely as untrusted data",
        "फ़ाइल का केवल छोटा हिस्सा सुरक्षित रूप से पढ़ेगा",
        "फाइलचा फक्त लहान भाग सुरक्षितपणे वाचेल"
      );
    case "check_rubric":
      return tr(
        language,
        "Checks files against the submission checklist",
        "चेकलिस्ट के अनुसार जाँचेगा कि कोई फ़ाइल छूटी तो नहीं",
        "चेकलिस्टनुसार कोणतीही फाइल सुटली नाही ना याची खात्री करेल"
      );
    case "classify":
      return tr(
        language,
        "Groups items into suggested categories",
        "फ़ाइलों को विषय या प्रकार के हिसाब से बाँटेगा",
        "फाइल्स विषय किंवा प्रकारानुसार गटात विभागणार"
      );
    case "summarise":
      return tr(
        language,
        "Creates a short summary of the collected items",
        "चयनित जानकारी का संक्षिप्त सारांश बनाएगा",
        "निवडलेल्या माहितीचा संक्षिप्त सारांश तयार करेल"
      );
    case "rename_copy":
      return dst
        ? tr(
            language,
            `Copies renamed files to ${dst} without touching originals`,
            `मूल फ़ाइल सुरक्षित रखते हुए ${dst} में नाम बदलकर कॉपी करेगा`,
            `मूळ फाइल सुरक्षित ठेवून ${dst} मध्ये नाव बदलून कॉपी करेल`
          )
        : tr(
            language,
            "Copies renamed files without modifying originals",
            "मूल फ़ाइल सुरक्षित रखते हुए नाम बदलकर कॉपी करेगा",
            "मूळ फाइल न बदलता नाव बदलून कॉपी करेल"
          );
    case "move":
      return dst
        ? tr(
            language,
            `Moves files into ${dst}`,
            `फ़ाइलों को ${dst} में ले जाएगा`,
            `फाइल्स ${dst} मध्ये हलवेल`
          )
        : tr(
            language,
            "Moves files into their destination folder",
            "फ़ाइलों को नए फ़ोल्डर में ले जाएगा",
            "फाइल्स नवीन फोल्डरमध्ये हलवेल"
          );
    case "zip":
      return dst
        ? tr(
            language,
            `Packages files into ${dst}`,
            `फ़ाइलों को ${dst} में पैक करेगा`,
            `फाइल्स ${dst} मध्ये पॅक करेल`
          )
        : tr(
            language,
            "Packages files into a zip archive",
            "फ़ाइलों को ज़िप संग्रह में पैक करेगा",
            "फाइल्स झिप संग्रहात पॅक करेल"
          );
    case "write_report":
      return dst
        ? tr(
            language,
            `Saves a readable report to ${dst}`,
            `${dst} में साफ़ रिपोर्ट सहेजेगा`,
            `${dst} मध्ये वाचण्याजोगा अहवाल जतन करेल`
          )
        : tr(
            language,
            "Saves a readable summary report",
            "परिणामों की साफ़ रिपोर्ट सहेजेगा",
            "निकालांचा वाचण्याजोगा अहवाल जतन करेल"
          );
    case "browser_goto":
      return url
        ? tr(
            language,
            `Opens allowed site ${url}`,
            `अनुमत साइट ${url} खोलेगा`,
            `परवानगी असलेली साइट ${url} उघडेल`
          )
        : tr(
            language,
            "Opens an allowed webpage",
            "अनुमत वेबपेज खोलेगा",
            "परवानगी असलेले वेबपृष्ठ उघडेल"
          );
    case "browser_click":
      return tr(
        language,
        "Clicks the target control on the page",
        "पेज पर सुरक्षित रूप से अगला बटन क्लिक करेगा",
        "पृष्ठावरील पुढील बटन सुरक्षितपणे क्लिक करेल"
      );
    case "browser_fill":
      return tr(
        language,
        "Fills a form field (never passwords)",
        "फ़ॉर्म फ़ील्ड भरेगा (पासवर्ड कभी नहीं)",
        "फॉर्म फील्ड भरेल (पासवर्ड कधीही नाही)"
      );
    case "browser_upload":
      return tr(
        language,
        "Attaches the file for upload",
        "चुनी हुई फ़ाइल अपलोड के लिए जोड़ेगा",
        "निवडलेली फाइल अपलोडसाठी जोडेल"
      );
    case "browser_download":
      return tr(
        language,
        "Saves the downloaded file into an allowed folder",
        "रसीद या फ़ाइल अनुमत फ़ोल्डर में सहेजेगा",
        "पावती किंवा फाइल परवानगी असलेल्या फोल्डरमध्ये जतन करेल"
      );
    case "browser_verify":
      return tr(
        language,
        "Confirms the expected page or receipt appeared",
        "जाँचेगा कि अपेक्षित परिणाम पेज पर दिख रहा है",
        "अपेक्षित निकाल पृष्ठावर दिसतोय का याची खात्री करेल"
      );
    case "approval":
      return (
        prompt ||
        tr(
          language,
          "Pauses and asks you before continuing",
          "आगे बढ़ने से पहले आपसे पूछेगा",
          "पुढे जाण्यापूर्वी तुम्हाला विचारेल"
        )
      );
    case "run_workflow":
      return wf
        ? tr(
            language,
            `Runs linked workflow ${wf}`,
            `जुड़ा हुआ वर्कफ़्लो ${wf} चलाएगा`,
            `जोडलेला वर्कफ्लो ${wf} चालवेल`
          )
        : tr(
            language,
            "Runs another saved workflow",
            "दूसरा सहेजा गया वर्कफ़्लो चलाएगा",
            "दुसरा जतन केलेला वर्कफ्लो चालवेल"
          );
    default:
      return tr(
        language,
        "Runs this validated workflow step",
        "तय किया गया सुरक्षित चरण चलाएगा",
        "हा प्रमाणित सुरक्षित टप्पा चालवेल"
      );
  }
}

export function formatRisk(risk: string, language: Language): string {
  const map: Record<string, StepCopy> = {
    low: { en: "View only", hi: "केवल देखना", mr: "फक्त पाहणे" },
    medium: { en: "Local changes", hi: "स्थानीय बदलाव", mr: "स्थानिक बदल" },
    high: { en: "External action", hi: "बाहरी कार्य", mr: "बाह्य क्रिया" },
    critical: { en: "Restricted", hi: "सीमित पहुँच", mr: "मर्यादित प्रवेश" },
  };
  const entry = map[risk];
  return entry ? tr(language, entry.en, entry.hi, entry.mr) : humanizeToken(risk);
}

export function formatStatus(status: string, language: Language): string {
  const map: Record<string, StepCopy> = {
    pending: { en: "Pending", hi: "बाकी", mr: "प्रलंबित" },
    running: { en: "Running", hi: "चल रहा है", mr: "सुरू आहे" },
    ok: { en: "Done", hi: "पूरा", mr: "पूर्ण" },
    completed: { en: "Done", hi: "पूरा", mr: "पूर्ण" },
    waiting_approval: { en: "Needs approval", hi: "अनुमति चाहिए", mr: "परवानगी हवी" },
    waiting_user: { en: "Waiting for you", hi: "आपकी बारी", mr: "तुमची प्रतीक्षा" },
    skipped: { en: "Skipped", hi: "छोड़ा गया", mr: "वगळले" },
    blocked: { en: "Blocked", hi: "रोका गया", mr: "थांबवले" },
    failed: { en: "Failed", hi: "असफल", mr: "अयशस्वी" },
    cancelled: { en: "Cancelled", hi: "रद्द", mr: "रद्द" },
  };
  const entry = map[status];
  return entry ? tr(language, entry.en, entry.hi, entry.mr) : humanizeToken(status);
}

export function formatPermissionChanges(
  added: Partial<WorkflowPermissions>,
  language: Language
): string[] {
  const lines: string[] = [];
  if (added.read_roles?.length) {
    lines.push(`${tr(language, "Read", "पढ़ना", "वाचन")}: ${added.read_roles.join(", ")}`);
  }
  if (added.write_roles?.length) {
    lines.push(`${tr(language, "Write", "लिखना", "लेखन")}: ${added.write_roles.join(", ")}`);
  }
  if (added.delete_roles?.length) {
    lines.push(`${tr(language, "Delete", "हटाना", "हटवणे")}: ${added.delete_roles.join(", ")}`);
  }
  if (added.network_domains?.length) {
    lines.push(`${tr(language, "Websites", "वेबसाइट", "वेबसाइट्स")}: ${added.network_domains.join(", ")}`);
  }
  if (added.external_actions?.length) {
    lines.push(
      `${tr(language, "External actions", "बाहरी कार्य", "बाह्य क्रिया")}: ${added.external_actions.join(", ")}`
    );
  }
  if (added.chain_workflows?.length) {
    lines.push(
      `${tr(language, "Linked workflows", "जुड़े वर्कफ़्लो", "जोडलेले वर्कफ्लो")}: ${added.chain_workflows.join(", ")}`
    );
  }
  return lines;
}
