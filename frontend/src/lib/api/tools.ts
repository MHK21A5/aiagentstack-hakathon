// TODO: confirm tool names with B/Habib
export const TOOL_CATALOG = [
  'scale_deployment',
  'restart_deployment',
  'get_pods',
  'list_pods',
  'get_deployments',
  'describe_pod',
  'get_pod_logs',
] as const

export type ToolName = (typeof TOOL_CATALOG)[number]
