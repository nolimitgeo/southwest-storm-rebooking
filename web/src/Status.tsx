import type { SuggestionStatus } from './api'
import { Icon } from './Icon'

const statuses = {
  ready_to_confirm: { label: 'Ready', icon: 'check' },
  split_party_confirm: { label: 'Split party', icon: 'split' },
  no_option_found: { label: 'No flight', icon: 'cross' },
} as const

/** Plain words, an icon and a colour, with the exact status value underneath. */
export function Status({ value }: { value: SuggestionStatus }) {
  const { label, icon } = statuses[value]
  return (
    <span className={`status ${value}`}>
      <i>
        <Icon name={icon} />
      </i>
      <span>
        {label} <small>{value}</small>
      </span>
    </span>
  )
}
