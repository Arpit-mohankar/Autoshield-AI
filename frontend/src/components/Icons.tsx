import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement>

const base = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  viewBox: '0 0 24 24',
  'aria-hidden': true,
}

export const ShieldIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.4 7.5 9.5 4.4-1.1 7.5-4.9 7.5-9.5V6L12 3Z" />
    <path d="m8.8 12.2 2.2 2.2 4.3-4.6" />
  </svg>
)

export const PaperclipIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="m20.5 11.5-8.3 8.3a5.2 5.2 0 0 1-7.4-7.4l8.3-8.3a3.5 3.5 0 0 1 4.9 4.9l-8.3 8.3a1.7 1.7 0 0 1-2.5-2.5l7.6-7.6" />
  </svg>
)

export const SendIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M5 12h13M12 5l7 7-7 7" />
  </svg>
)

export const XIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M6 6l12 12M18 6 6 18" />
  </svg>
)

export const RefreshIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5M20 4v4.5h-4.5M20 12a8 8 0 0 1-13.7 5.6L4 15.5M4 20v-4.5h4.5" />
  </svg>
)

export const WrenchIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M14.7 6.3a4 4 0 0 0 5 5L13 18l-3 3-3-3 3-3 6.7-6.7Z" />
    <path d="M14.7 6.3 17 4l3 3-2.3 2.3" />
  </svg>
)

export const AlertIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M12 9v4M12 17h.01" />
    <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
  </svg>
)

export const ThumbUpIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M7 10v11H4V10h3Zm0 0 4.2-7a2 2 0 0 1 3.6 1.5L14 9h5.2a2 2 0 0 1 2 2.4l-1.6 8A2 2 0 0 1 17.6 21H7" />
  </svg>
)

export const ThumbDownIcon = (p: IconProps) => (
  <svg {...base} {...p}>
    <path d="M17 14V3h3v11h-3Zm0 0-4.2 7a2 2 0 0 1-3.6-1.5L10 15H4.8a2 2 0 0 1-2-2.4l1.6-8A2 2 0 0 1 6.4 3H17" />
  </svg>
)
