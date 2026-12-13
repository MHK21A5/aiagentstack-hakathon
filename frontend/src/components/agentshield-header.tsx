import { Bot, LogOut, ShieldCheck } from 'lucide-react'
import {
  clearAccessToken,
  getAccessToken,
  getAuthenticatedUser,
  TRANSPORT_MODE,
  useClusterDeploymentQuery,
} from '@/lib/api'
import { ConfigDrawer } from '@/components/config-drawer'
import { Header } from '@/components/layout/header'
import { Search } from '@/components/search'
import { ThemeSwitch } from '@/components/theme-switch'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

interface AgentShieldHeaderProps {
  title: string
}

export function AgentShieldHeader({ title }: AgentShieldHeaderProps) {
  const clusterQuery = useClusterDeploymentQuery()
  const isRealMode = TRANSPORT_MODE === 'real'
  const authenticatedUser = isRealMode ? getAuthenticatedUser() : null
  const hasSession = isRealMode && Boolean(getAccessToken())

  const gatewayConnected =
    TRANSPORT_MODE === 'fixture' ||
    (!clusterQuery.isError && Boolean(clusterQuery.data))

  return (
    <Header
      fixed
      className='app-topbar glass-subtle h-14 flex-nowrap items-center justify-between gap-3 border-b border-border/80 bg-background/90'
    >
      <div className='flex shrink-0 items-center gap-2 whitespace-nowrap text-sm'>
        <span className='hidden text-muted-foreground sm:inline'>
          Control Center
        </span>
        <span className='hidden text-muted-foreground sm:inline'>/</span>
        <span className='font-semibold tracking-tight'>{title}</span>
      </div>

      <div className='ms-auto flex shrink-0 flex-nowrap items-center gap-2 sm:gap-2.5'>
        <Badge
          variant='outline'
          className={
            gatewayConnected
              ? 'hidden shrink-0 whitespace-nowrap gap-1.5 border-emerald-200 bg-emerald-50 text-[11px] font-medium text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400 md:inline-flex'
              : 'hidden shrink-0 whitespace-nowrap gap-1.5 border-amber-300 bg-amber-50 text-[11px] font-medium text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400 md:inline-flex'
          }
        >
          <ShieldCheck className='size-3.5 shrink-0' aria-hidden='true' />
          <span>
            {gatewayConnected
              ? 'Gateway Connected'
              : 'Gateway Unreachable'}
          </span>
        </Badge>

        <Badge
          variant='outline'
          className='hidden shrink-0 whitespace-nowrap gap-1.5 border-sky-200 bg-sky-50 text-[11px] font-medium text-sky-700 dark:border-cyan-500/30 dark:bg-cyan-500/15 dark:text-cyan-400 lg:inline-flex'
        >
          <Bot className='size-3.5 shrink-0' aria-hidden='true' />
          <span>LangGraph Agent • MCP Client</span>
        </Badge>

        <Search className='w-20 shrink-0 sm:w-28 md:w-20 lg:w-28 xl:w-56' />
        <ThemeSwitch />
        <ConfigDrawer />

        {hasSession && (
          <div className='flex shrink-0 items-center gap-2 whitespace-nowrap border-s border-border/80 ps-2'>
            {authenticatedUser && (
              <span className='hidden shrink-0 whitespace-nowrap font-mono text-xs text-muted-foreground xl:inline'>
                {authenticatedUser.username}
              </span>
            )}
            <Button
              variant='outline'
              size='sm'
              onClick={() => clearAccessToken()}
              className='h-8 shrink-0 whitespace-nowrap gap-1.5 text-xs'
            >
              <LogOut className='size-3.5 shrink-0' aria-hidden='true' />
              <span>Sign out</span>
            </Button>
          </div>
        )}
      </div>
    </Header>
  )
}
