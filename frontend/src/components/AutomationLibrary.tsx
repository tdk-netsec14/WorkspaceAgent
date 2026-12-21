import {
  automationTemplates,
  type AutomationTemplate,
  type TemplateCapability,
} from "../automationTemplates";

const capabilityLabels: Record<TemplateCapability, string> = {
  sheets: "Sheets",
  gmail: "Gmail",
  calendar: "Calendar",
  sheet_add: "Add tasks · approval",
  sheet_update: "Update status · approval",
  calendar_list: "List meetings",
  calendar_reschedule: "Reschedule · approval",
};

interface Props {
  blockedReason: string | null;
  notice: string;
  onSelect: (template: AutomationTemplate) => void;
  onOpenWorkspace: () => void;
}

export default function AutomationLibrary({
  blockedReason,
  notice,
  onSelect,
  onOpenWorkspace,
}: Props) {
  const message = blockedReason ?? notice;

  return (
    <section
      className="automation-library"
      aria-labelledby="automation-heading"
    >
      <div className="automation-heading">
        <h2 id="automation-heading">Automation templates</h2>

        <p>
  Choose a reusable request, replace any placeholders,
  configure resources and review permissions before each run.
</p>
      </div>

      {message && (
        <div className="automation-notice">
          <p className="notice" role="status">
            {message}
          </p>

          <button type="button" onClick={onOpenWorkspace}>
            Open Workspace
          </button>
        </div>
      )}

      <ul className="automation-grid">
        {automationTemplates.map(template => (
          <li key={template.id} className="automation-card">
            <h3>{template.title}</h3>

            <p>{template.description}</p>

            <ul
              className="permissions"
              aria-label="Template capabilities"
            >
              {template.capabilities.map(capability => (
                <li key={capability}>
                  {capabilityLabels[capability]}
                </li>
              ))}
            </ul>

            <button
              type="button"
              className="primary"
              aria-label={`Use template: ${template.title}`}
              disabled={blockedReason !== null}
              onClick={() => onSelect(template)}
            >
              Use template
            </button>
          </li>
        ))}
      </ul>

      <p className="fine">
        Templates are manually launched. They do not store
        recipients, spreadsheet URLs, calendar windows or approvals.
      </p>
    </section>
  );
}