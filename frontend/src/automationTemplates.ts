import {
  initialFields,
  type WorkflowFields,
} from "./workflowInput";

export type TemplateCapability =
  | "sheets"
  | "gmail"
  | "calendar"
  | "sheet_add"
  | "sheet_update"
  | "calendar_list"
  | "calendar_reschedule";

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
    description: "Review task completion, overdue work and project progress.",
    request:
      "Read the permitted task spreadsheet and analyse task completion and overdue tasks. Summarize the key findings and priorities.",
    capabilities: ["sheets"],
  },
  {
    id: "follow-up",
    title: "Follow-up email",
    description: "Prepare a follow-up draft for a selected recipient.",
    request:
      "Propose a concise professional follow-up email for the permitted recipient, asking for a project progress update. Leave it as a proposal for review.",
    capabilities: ["gmail"],
  },
  {
    id: "meeting-planner",
    title: "Meeting planner",
    description: "Find a free slot and propose a meeting.",
    request:
      "Check availability within the permitted calendar window. If a matching slot is available, propose a meeting titled Project Review using the requested duration. Otherwise report that no matching slot was found.",
    capabilities: ["calendar"],
  },
  {
    id: "status-email",
    title: "Project status email",
    description: "Draft a progress report from saved task statistics.",
    request:
      "Read and analyse the permitted task spreadsheet. Propose a concise progress report email for the permitted recipient using the saved task statistics and overdue work.",
    capabilities: ["sheets", "gmail"],
  },
  {
    id: "task-review",
    title: "Task review meeting",
    description: "Review overdue tasks and propose a calendar meeting.",
    request:
      "Read and analyse the permitted task spreadsheet. Identify overdue work. Check calendar availability and, if a matching slot exists, propose a task review meeting using the permitted duration.",
    capabilities: ["sheets", "calendar"],
  },
  {
    id: "meeting-coordination",
    title: "Meeting coordination",
    description: "Find a meeting slot and draft a message about it.",
    request:
      "Check availability within the permitted calendar window. If a matching slot exists, propose a project meeting and a Gmail draft for the permitted recipient describing the proposed time. Make clear the meeting is not yet confirmed. If no slot exists, report that outcome.",
    capabilities: ["gmail", "calendar"],
  },
  {
    id: "project-review-pack",
    title: "Project review pack",
    description: "Combine task analysis, an email draft and a proposed meeting.",
    request:
      "Read and analyse the permitted task spreadsheet. Summarize overdue tasks and propose a progress report draft for the permitted recipient. Check calendar availability and, if a matching slot exists, propose a project review meeting. Identify which actions require approval.",
    capabilities: ["sheets", "gmail", "calendar"],
  },
  {
    id: "upcoming-meetings",
    title: "Upcoming meetings",
    description:
      "List calendar events within your selected date range.",
    request:
      "List calendar events within the confirmed listing window. Summarize the meetings using the returned results and mention if the listing is incomplete.",
    capabilities: ["calendar_list"],
  },

  {
    id: "add-project-task",
    title: "Add a project task",
    description:
      "Propose a new task with an owner and deadline.",
    request:
      "Read the permitted task spreadsheet first. Propose adding the task [TASK NAME], assigned to [OWNER], due on [YYYY-MM-DD]. Do not propose an addition if the task already exists.",
    capabilities: ["sheets", "sheet_add"],
  },

  {
    id: "update-task-progress",
    title: "Update task progress",
    description:
      "Review a proposed status change for an existing task.",
    request:
      "Read the permitted task spreadsheet first. Identify the exact task [TASK NAME] and propose changing its status to [Pending / In progress / Completed]. Do not propose a change if the task is missing or ambiguous.",
    capabilities: ["sheets", "sheet_update"],
  },

  {
    id: "reschedule-meeting",
    title: "Reschedule a meeting",
    description:
      "Propose a new time for an eligible meeting without changing its duration.",
    request:
      "List events in the permitted window first. Find the exact event [MEETING TITLE] and propose moving it to [NEW DATE AND TIME]. Preserve its duration. Do not propose a change if the listing is incomplete or the meeting is ineligible.",
    capabilities: ["calendar_list", "calendar_reschedule"],
  },
];

export function fieldsForTemplate(
  template: AutomationTemplate,
): WorkflowFields {
  return {
    ...initialFields,

    request: template.request,

    allowSheet:
      template.capabilities.includes("sheets"),

    allowDraft:
      template.capabilities.includes("gmail"),

    allowEvent:
      template.capabilities.includes("calendar"),

    allowAddTask:
      template.capabilities.includes("sheet_add"),

    allowUpdateTaskStatus:
      template.capabilities.includes("sheet_update"),

    allowListEvents:
      template.capabilities.includes("calendar_list"),

    allowRescheduleEvent:
      template.capabilities.includes("calendar_reschedule"),
  };
}