import { createFileRoute } from '@tanstack/react-router'
import { BenchmarksPage } from '@/features/benchmarks'

export const Route = createFileRoute('/_authenticated/benchmarks/')({
  component: BenchmarksPage,
})
