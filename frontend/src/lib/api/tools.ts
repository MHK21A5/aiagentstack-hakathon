export const TOOL_CATALOG = [
  'get_deployment',
  'read_logs',
  'scale_deployment',
  'restart_deployment',
] as const

export type ToolName = (typeof TOOL_CATALOG)[number]
