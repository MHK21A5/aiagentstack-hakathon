import {
  Activity,
  BellRing,
  FileCheck2,
  ScrollText,
  Server,
  Shield,
  ShieldAlert,
} from 'lucide-react'
import { type SidebarData } from '../types'

export const sidebarData: SidebarData = {
  user: {
    name: 'Operator',
    email: 'operator@agentshield.local',
    avatar: '',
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
          title: 'Control Center',
          url: '/control',
          icon: Shield,
        },
        {
          title: 'Cluster & Pods',
          url: '/cluster',
          icon: Server,
        },
        {
          title: 'Alerts',
          url: '/alerts',
          icon: BellRing,
        },
        {
          title: 'Contracts',
          url: '/contract',
          icon: FileCheck2,
        },
        {
          title: 'Approvals',
          url: '/approvals',
          icon: ShieldAlert,
        },
        {
          title: 'Audit Trail',
          url: '/audit',
          icon: ScrollText,
        },
        {
          title: 'MCP Gateway Policy',
          url: '/policy',
          icon: Shield,
        },
        {
          title: 'Benchmarks (50-case)',
          url: '/benchmarks',
          icon: Activity,
        },
      ],
    },
  ],
}
