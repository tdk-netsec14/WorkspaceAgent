import { useState } from "react";
import {
  automationTemplates,
  type AutomationTemplate,
  type TemplateCapability,
} from "../automationTemplates";
import { ProductIcon, type WorkspaceProduct } from "./WorkspaceIcons";
import "../automations.css";

type IntegrationFilter = "all" | WorkspaceProduct;

const integrationLabels: Record<WorkspaceProduct, string> = {
  sheets: "Google Sheets",
  gmail: "Gmail",
  calendar: "Google Calendar",
};

const capabilityIntegrations: Record<TemplateCapability, WorkspaceProduct> = {
  sheets: "sheets",
  gmail: "gmail",
  calendar: "calendar",
  sheet_add: "sheets",
  sheet_update: "sheets",
  calendar_list: "calendar",
  calendar_reschedule: "calendar",
};

const capabilityLabels: Record<TemplateCapability, string> = {
  sheets: "Read and analyse tasks",
  gmail: "Draft email",
  calendar: "Check availability and propose event",
  sheet_add: "Add tasks",
  sheet_update: "Update task status",
  calendar_list: "List meetings",
  calendar_reschedule: "Reschedule meetings",
};

const approvalCapabilities = new Set<TemplateCapability>([
  "gmail", "calendar", "sheet_add", "sheet_update", "calendar_reschedule",
]);

const filters: readonly { value: IntegrationFilter; label: string }[] = [
  { value: "all", label: `All (${automationTemplates.length})` },
  { value: "sheets", label: "Google Sheets" },
  { value: "gmail", label: "Gmail" },
  { value: "calendar", label: "Calendar" },
];

function integrationsFor(template: AutomationTemplate): WorkspaceProduct[] {
  return [...new Set(template.capabilities.map(
    capability => capabilityIntegrations[capability],
  ))];
}

function matchesSearch(template: AutomationTemplate, search: string) {
  const searchable = [
    template.title,
    template.description,
    ...integrationsFor(template).map(integration => integrationLabels[integration]),
    ...template.capabilities.map(capability => capabilityLabels[capability]),
  ].join(" ").toLowerCase();

  return search.trim().toLowerCase().split(/\s+/)
    .every(word => searchable.includes(word));
}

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
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<IntegrationFilter>("all");

  const message = blockedReason ?? notice;
  const filtersActive = filter !== "all" || search !== "";
  const visible = automationTemplates.filter(template =>
    (filter === "all" || integrationsFor(template).includes(filter)) &&
    matchesSearch(template, search),
  );

  function resetFilters() {
    setSearch("");
    setFilter("all");
  }

  return (
    <section className="automation-library" aria-label="Automation templates">
      <header className="automation-heading">
        <div>
          <p>Start with a reusable template and configure it with your own workspace resources.</p>
        </div>
        <label className="automation-search">
          <span className="shell-visually-hidden">Search templates</span>
          <input
            type="search"
            value={search}
            placeholder="Search templates..."
            maxLength={200}
            autoComplete="off"
            onChange={event => setSearch(event.target.value)}
          />
        </label>
      </header>

      <div className="automation-toolbar">
        <div className="automation-filters" role="group" aria-label="Filter templates by integration">
          {filters.map(option => (
            <button
              key={option.value}
              type="button"
              aria-pressed={filter === option.value}
              onClick={() => setFilter(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>
        <div className="automation-filter-summary">
          <span className={filtersActive ? "metadata" : "shell-visually-hidden"} aria-live="polite">
            {visible.length} of {automationTemplates.length} templates
          </span>
          {filtersActive && (
            <button type="button" onClick={resetFilters} className="automation-reset">
              Clear filters
            </button>
          )}
        </div>
      </div>

      {message && (
        <div className="automation-notice">
          <p className="notice" role="status">{message}</p>
          <button type="button" onClick={onOpenWorkspace}>Open Workspace</button>
        </div>
      )}

      {visible.length ? (
        <ul className="automation-grid" aria-label="Workflow templates">
          {visible.map(template => {
            const integrations = integrationsFor(template);
            const requiresApproval = template.capabilities.some(
              capability => approvalCapabilities.has(capability),
            );

            return (
              <li key={template.id} className="automation-card">
                <div className="automation-card-top">
                  <span className="automation-service">
                    {integrations.map(integration => integrationLabels[integration]).join(" + ")}
                  </span>
                  <span className="automation-icons" aria-hidden="true">
                    {integrations.map(integration => (
                      <ProductIcon key={integration} product={integration} size={20} />
                    ))}
                  </span>
                </div>

                <h3>{template.title}</h3>
                <p>{template.description}</p>

                <div className="automation-card-bottom">
                  <span className={`automation-access ${requiresApproval ? "automation-write" : "automation-read"}`}>
                    {requiresApproval ? "Changes require approval" : "Read only"}
                  </span>
                  <button
                    type="button"
                    className="automation-use"
                    aria-label={`Use template: ${template.title}`}
                    disabled={blockedReason !== null}
                    onClick={() => onSelect(template)}
                  >
                    Use template
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="automation-empty">
          <h3>No templates match your filters</h3>
          <p>Try another search or integration.</p>
          <button type="button" onClick={resetFilters}>Show all templates</button>
        </div>
      )}

      <p className="fine automation-footnote">
        Templates start requests, not scheduled jobs. Review permissions before each run and approve external changes separately.
      </p>
    </section>
  );
}
