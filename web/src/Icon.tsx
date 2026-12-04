const paths = {
  check: 'M5 12.5l4.5 4.5L19 7.5',
  split: 'M12 21v-7M12 14L5 5M12 14l7-9M5 10V5h5M19 10V5h-5',
  cross: 'M6 6l12 12M18 6L6 18',
  tag: 'M4 4h8l8 8-8 8-8-8zM8.5 8.5h0',
  warning: 'M12 4l9 16H3zM12 10v4M12 17h0',
}

export const Icon = ({ name }: { name: keyof typeof paths }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d={paths[name]} />
  </svg>
)
