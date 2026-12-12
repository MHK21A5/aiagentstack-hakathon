import { useLayout } from '@/context/layout-provider'
import {
  getAuthenticatedUser,
  TRANSPORT_MODE,
  useApprovalsQuery,
  useContractQuery,
} from '@/lib/api'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarRail,
} from '@/components/ui/sidebar'
import { sidebarData } from './data/sidebar-data'
import { NavGroup } from './nav-group'
import { NavUser } from './nav-user'
import { TeamSwitcher } from './team-switcher'

export function AppSidebar() {
  const { collapsible, variant } = useLayout()
  const { data: contract } = useContractQuery()
  const { data: approvals } = useApprovalsQuery()

  const authenticatedUser =
    TRANSPORT_MODE === 'real' ? getAuthenticatedUser() : null
  const sidebarUser = authenticatedUser
    ? {
        ...sidebarData.user,
        name: authenticatedUser.username,
        email: `${authenticatedUser.role} • active`,
      }
    : sidebarData.user

  const nowMs = Date.now()
  const isContractExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= nowMs
      : false)
  const activeCount =
    contract?.status === 'ACTIVE' && !isContractExpired ? 1 : 0

  const pendingCount = (approvals ?? []).filter(
    (a) => a.state === 'REVIEW' && new Date(a.deadline).getTime() > nowMs
  ).length

  const navGroups = sidebarData.navGroups.map((group) => ({
    ...group,
    items: group.items.map((item) => {
      if (item.url === '/alerts') {
        return {
          ...item,
          badge: '3',
          badgeClassName:
            'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
        }
      }
      if (item.url === '/contract' && activeCount > 0) {
        return {
          ...item,
          badge: `${activeCount} Active`,
          badgeClassName:
            'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
        }
      }
      if (item.url === '/approvals' && pendingCount > 0) {
        return {
          ...item,
          badge: `${pendingCount} Pending`,
          badgeClassName:
            'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
        }
      }
      return item
    }),
  }))

  return (
    <Sidebar collapsible={collapsible} variant={variant}>
      <SidebarHeader>
        <TeamSwitcher teams={sidebarData.teams} />
      </SidebarHeader>
      <SidebarContent>
        {navGroups.map((props) => (
          <NavGroup key={props.title} {...props} />
        ))}
      </SidebarContent>
      <SidebarFooter>
        <NavUser user={sidebarUser} />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
