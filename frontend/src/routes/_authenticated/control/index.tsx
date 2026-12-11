import { createFileRoute } from '@tanstack/react-router'
import { ControlPage } from '@/features/control'

export const Route = createFileRoute('/_authenticated/control/')({
  component: ControlPage,
})
