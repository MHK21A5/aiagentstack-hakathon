import { ConfigDrawer } from '@/components/config-drawer'
import { Header } from '@/components/layout/header'
import { Search } from '@/components/search'
import { ThemeSwitch } from '@/components/theme-switch'

interface AgentShieldHeaderProps {
  title: string
}

export function AgentShieldHeader({ title }: AgentShieldHeaderProps) {
  return (
    <Header fixed>
      <span className='text-sm font-semibold tracking-tight'>{title}</span>
      <div className='ms-auto flex items-center space-x-4'>
        <Search />
        <ThemeSwitch />
        <ConfigDrawer />
      </div>
    </Header>
  )
}
