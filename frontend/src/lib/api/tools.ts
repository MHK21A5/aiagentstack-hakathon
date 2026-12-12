export const TOOL_CATALOG = [
  'get_deployments',
  'get_pod_logs',
  'scale_deployment',
  'restart_deployment',
  'get_pods',
  'list_pods',
  'describe_pod',
] as const

export type ToolName = (typeof TOOL_CATALOG)[number]

export const EXECUTABLE_CONTRACT_ACTIONS = [
  'get_deployments',
  'get_pod_logs',
  'scale_deployment',
  'restart_deployment',
] as const

export type ExecutableContractAction = (typeof EXECUTABLE_CONTRACT_ACTIONS)[number]

export function isExecutableContractAction(
  tool: string
): tool is ExecutableContractAction {
  return (EXECUTABLE_CONTRACT_ACTIONS as readonly string[]).includes(tool)
}
