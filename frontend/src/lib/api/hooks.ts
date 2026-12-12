import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  POLL_INTERVAL_MS,
  apiClient,
  isEndpointUnavailableError,
} from './client'
import type { ApproveRequest, ContractCreatePayload } from './types'

export const apiKeys = {
  contract: ['agentshield', 'contract'] as const,
  approvals: ['agentshield', 'approvals'] as const,
  audit: ['agentshield', 'audit'] as const,
}

export function useContractQuery() {
  return useQuery({
    queryKey: apiKeys.contract,
    queryFn: () => apiClient.getContract(),
    refetchInterval: POLL_INTERVAL_MS,
    staleTime: POLL_INTERVAL_MS * 2,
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
    mutationFn: () => apiClient.confirmContract(),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
    },
  })
}

export function useRevokeContractMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiClient.revokeContract(),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
    },
  })
}

export function useStartRunMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (objective: string) => apiClient.startRun(objective),
    onSuccess: (data) => {
      queryClient.setQueryData(apiKeys.contract, data)
      queryClient.invalidateQueries({ queryKey: apiKeys.contract })
      queryClient.invalidateQueries({ queryKey: apiKeys.audit })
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
