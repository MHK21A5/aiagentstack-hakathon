import { useLayout } from '@/context/layout-provider'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarRail,
} from '@/components/ui/sidebar'
// import { AppTitle } from './app-title'
import { sidebarData } from './data/sidebar-data'
import { NavGroup } from './nav-group'
import { NavUser } from './nav-user'
import { SidebarSponsors } from './sidebar-sponsors'
import { TeamSwitcher } from './team-switcher'
import { getAuthenticatedUser, TRANSPORT_MODE } from '@/lib/api'

export function AppSidebar() {
  const { collapsible, variant } = useLayout()
  const authenticatedUser =
    TRANSPORT_MODE === 'real' ? getAuthenticatedUser() : null
  const sidebarUser = authenticatedUser
    ? {
        ...sidebarData.user,
        name: authenticatedUser.username,
        email: authenticatedUser.role,
      }
    : sidebarData.user
  return (
    <Sidebar collapsible={collapsible} variant={variant}>
      <SidebarHeader>
        <TeamSwitcher teams={sidebarData.teams} />

        {/* Replace <TeamSwitch /> with the following <AppTitle />
         /* if you want to use the normal app title instead of TeamSwitch dropdown */}
        {/* <AppTitle /> */}
      </SidebarHeader>
      <SidebarContent>
        {sidebarData.navGroups.map((props) => (
          <NavGroup key={props.title} {...props} />
        ))}
      </SidebarContent>
      <SidebarFooter>
        <SidebarSponsors />
        <NavUser user={sidebarUser} />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
