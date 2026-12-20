import {
  initialFields,
  type WorkflowFields,
} from "./workflowInput";

export type TemplateCapability = "sheets" | "gmail" | "calendar";

export interface AutomationTemplate {
  id: string;
  title: string;
  description: string;
  request: string;
  capabilities: readonly TemplateCapability[];
}

export const automationTemplates: readonly AutomationTemplate[] = [
  {
    id: "task-health",
    title: "Task health report",
    description: "Identify overdue work and summarize project progress.",
    request:
      "Read the permitted task spreadsheet and analyse task completion and overdue tasks. Summarize the key findings and priorities.",
    capabilities: ["sheets"],
  },
  {
    id: "follow-up",
    title: "Follow-up email",
    description: "Prepare a professional follow-up for a recipient.",
    request:
      "Propose a concise professional follow-up email for the permitted recipient, asking for a project progress update. Leave it as a proposal for review.",
    capabilities: ["gmail"],
  },
  {
    id: "meeting-planner",
    title: "Meeting planner",
    description: "Find a free slot in a permitted calendar window.",
    request:
      "Check availability within the permitted calendar window. If a matching slot is available, propose a meeting titled Project Review using the requested duration. Otherwise report that no matching slot was found.",
    capabilities: ["calendar"],
  },
  {
    id: "status-email",
    title: "Project status email",
    description: "Turn task analysis into a progress report draft.",
    request:
      "Read and analyse the permitted task spreadsheet. Propose a concise progress report email for the permitted recipient using the saved task statistics and overdue work.",
    capabilities: ["sheets", "gmail"],
  },
  {
    id: "task-review",
    title: "Task review meeting",
    description: "Analyse task priorities and propose a review session.",
    request:
      "Read and analyse the permitted task spreadsheet. Identify overdue work. Check calendar availability and, if a matching slot exists, propose a task review meeting using the permitted duration.",
    capabilities: ["sheets", "calendar"],
  },
  {
    id: "meeting-coordination",
    title: "Meeting coordination",
    description: "Propose a meeting and prepare its correspondence.",
    request:
      "Check availability within the permitted calendar window. If a matching slot exists, propose a project meeting and a Gmail draft for the permitted recipient describing the proposed time. Make clear the meeting is not yet confirmed. If no slot exists, report that outcome.",
    capabilities: ["gmail", "calendar"],
  },
  {
    id: "project-review-pack",
    title: "Project review pack",
    description: "Combine task analysis, a report draft and meeting planning.",
    request:
      "Read and analyse the permitted task spreadsheet. Summarize overdue tasks and propose a progress report draft for the permitted recipient. Check calendar availability and, if a matching slot exists, propose a project review meeting. Identify which actions require approval.",
    capabilities: ["sheets", "gmail", "calendar"],
  },
];

export function fieldsForTemplate(
  template: AutomationTemplate,
): WorkflowFields {
  return {
    ...initialFields,
    request: template.request,
    allowSheet: template.capabilities.includes("sheets"),
    allowDraft: template.capabilities.includes("gmail"),
    allowEvent: template.capabilities.includes("calendar"),
  };
}