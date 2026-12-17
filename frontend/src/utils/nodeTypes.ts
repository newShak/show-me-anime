export const NODE_TYPE_OPTIONS = [
  { value: 'container', label: '容器' },
  { value: 'album', label: '相册' },
  { value: 'both', label: '混合' },
] as const

const NODE_TYPES = new Set<string>(NODE_TYPE_OPTIONS.map((item) => item.value))

export const parseNodeTypes = (raw: unknown) => {
  const text = typeof raw === 'string' ? raw : ''
  return text
    .split(',')
    .map((part) => part.trim())
    .filter((part) => NODE_TYPES.has(part))
}

export const filterByNodeType = <T extends { node_type: string }>(nodes: T[], types: string[]) => {
  if (!types.length) return nodes
  const allow = new Set(types)
  return nodes.filter((node) => allow.has(node.node_type))
}

export const nodeTypeLabel = (value: string) =>
  NODE_TYPE_OPTIONS.find((item) => item.value === value)?.label ?? value
