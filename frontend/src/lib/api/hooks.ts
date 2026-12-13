import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  POLL_INTERVAL_MS,
  apiClient,
  isEndpointUnavailableError,
  isGatewayUnreachableError,
} from './client'
import type {
  ApproveRequest,
  ContractCreatePayload,
  ProposerCreatePayload,
} from './types'

export const apiKeys = {
  contract: ['agentshield', 'contract'] as const,
  approvals: ['agentshield', 'approvals'] as const,
  audit: ['agentshield', 'audit'] as const,
  clusterDeployment: ['agentshield', 'cluster', 'deployment'] as const,
  executions: ['agentshield', 'executions'] as const,
  proposers: ['agentshield', 'proposers'] as const,
  proposerProviders: ['agentshield', 'proposers', 'providers'] as const,
}

export function useContractQuery() {
  return useQuery({
    queryKey: apiKeys.contract,
    queryFn: () => apiClient.getContract(),
    refetchInterval: POLL_INTERVAL_MS,
    staleTime: POLL_INTERVAL_MS * 2,
  })
}

export function useExecutionsQuery() {
  return useQuery({
    queryKey: apiKeys.executions,
    queryFn: () => apiClient.getExecutions(),
    refetchInterval: POLL_INTERVAL_MS,
    staleTime: POLL_INTERVAL_MS,
  })
}

export function useCreateContractMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: ContractCreatePayload) =>
      apiClient.createContract(payload),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
    },
  })
}

export function useConfirmContractMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (contractId?: string) => apiClient.confirmContract(contractId),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
    },
  })
}

export function useRevokeContractMutation() {
  const queryClient = useQueryClient()
  return useMutation({
      mutationFn: (contractId: string) => apiClient.revokeContract(contractId),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
    },
  })
}

export function useStartRunMutation() {
  const queryClient = useQueryClient()
  return useMutation({
      mutationFn: (request: { contractId: string; objective?: string }) =>
        apiClient.startRun(request.contractId, request.objective),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
      queryClient.invalidateQueries({ queryKey: apiKeys.executions })
    },
  })
}

export function useApprovalsQuery() {
  return useQuery({
    queryKey: apiKeys.approvals,
    queryFn: () => apiClient.getApprovals(),
    refetchInterval: POLL_INTERVAL_MS,
    staleTime: POLL_INTERVAL_MS * 2,
    retry: (failureCount, err) =>
      !isEndpointUnavailableError(err) && failureCount < 2,
  })
}

export function useApproveActionMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: ApproveRequest }) =>
      apiClient.approveAction(id, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiKeys.approvals })
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
    },
  })
}

export function useRejectActionMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: ApproveRequest }) =>
      apiClient.rejectAction(id, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiKeys.approvals })
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
    },
  })
}

export function useAuditQuery() {
  return useQuery({
    queryKey: apiKeys.audit,
    queryFn: () => apiClient.getAuditLog(),
    refetchInterval: POLL_INTERVAL_MS,
    staleTime: POLL_INTERVAL_MS * 2,
    retry: (failureCount, err) =>
      !isEndpointUnavailableError(err) && failureCount < 2,
  })
}

export const CLUSTER_POLL_INTERVAL_MS = 10_000

export function useClusterDeploymentQuery() {
  return useQuery({
    queryKey: apiKeys.clusterDeployment,
    queryFn: () => apiClient.getClusterDeployment(),
    refetchInterval: CLUSTER_POLL_INTERVAL_MS,
    staleTime: CLUSTER_POLL_INTERVAL_MS,
    retry: (failureCount, err) =>
      !isGatewayUnreachableError(err) &&
      !isEndpointUnavailableError(err) &&
      failureCount < 2,
  })
}

export function useProposerProvidersQuery(enabled = true) {
  return useQuery({
    queryKey: apiKeys.proposerProviders,
    queryFn: () => apiClient.getProposerProviders(),
    enabled,
    staleTime: 30_000,
    retry: (failureCount, err) =>
      !isEndpointUnavailableError(err) && failureCount < 2,
  })
}

export function useProposersQuery() {
  return useQuery({
    queryKey: apiKeys.proposers,
    queryFn: () => apiClient.getProposers(),
    refetchInterval: POLL_INTERVAL_MS,
    staleTime: POLL_INTERVAL_MS,
    retry: (failureCount, err) =>
      !isEndpointUnavailableError(err) && failureCount < 2,
  })
}

export function useCreateProposerMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: ProposerCreatePayload) => apiClient.createProposer(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiKeys.proposers })
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
    },
  })
}

export function useSetProposerEnabledMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ agentId, enabled }: { agentId: string; enabled: boolean }) =>
      apiClient.setProposerEnabled(agentId, enabled),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiKeys.proposers })
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
    },
  })
}

export function useAgentProposalMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (objective: string) => apiClient.createAgentProposal(objective),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
    },
  })
}
