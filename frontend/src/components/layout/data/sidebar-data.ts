import { FileCheck2, ScrollText, Shield, ShieldAlert } from 'lucide-react'
import { type SidebarData } from '../types'

export const sidebarData: SidebarData = {
  user: {
    name: 'Operator',
    email: 'operator@agentshield.local',
    avatar: '/avatars/shadcn.jpg',
  },
  teams: [
    {
      name: 'AgentShield',
      logo: Shield,
      plan: 'Control Center',
    },
  ],
  navGroups: [
    {
      title: 'AgentShield',
      items: [
        {
          title: 'Control',
          url: '/control',
          icon: Shield,
        },
        {
          title: 'Contract',
          url: '/contract',
          icon: FileCheck2,
        },
        {
          title: 'Approvals',
          url: '/approvals',
          icon: ShieldAlert,
        },
        {
          title: 'Audit',
          url: '/audit',
          icon: ScrollText,
        },
      ],
    },
  ],
}
