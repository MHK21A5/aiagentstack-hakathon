import { createFileRoute } from '@tanstack/react-router'
import { PolicyPage } from '@/features/policy'

export const Route = createFileRoute('/_authenticated/policy/')({
  component: PolicyPage,
})
