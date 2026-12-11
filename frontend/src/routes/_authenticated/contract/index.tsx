import { createFileRoute } from '@tanstack/react-router'
import { ContractPage } from '@/features/contract'

export const Route = createFileRoute('/_authenticated/contract/')({
  component: ContractPage,
})
