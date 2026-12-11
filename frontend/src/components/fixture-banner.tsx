import { AlertTriangle } from 'lucide-react'
import { FIXTURE_DATA_LABEL, TRANSPORT_MODE } from '@/lib/api'

export function FixtureBanner() {
  if (TRANSPORT_MODE !== 'fixture') {
    return null
  }

  return (
    <div
      role='status'
      aria-live='polite'
      className='flex items-center gap-2 border-b border-amber-500/30 bg-amber-500/10 px-4 py-2 text-xs font-medium text-amber-900 dark:text-amber-200'
    >
      <AlertTriangle className='size-4 shrink-0 text-amber-600 dark:text-amber-400' aria-hidden='true' />
      <span className='rounded bg-amber-500/20 px-1.5 py-0.5 font-mono font-bold tracking-wider'>
        {FIXTURE_DATA_LABEL}
      </span>
      <span>
        Transport is using local fixture data (set <code className='font-mono'>VITE_API_URL</code> to connect to a live backend).
      </span>
    </div>
  )
}
