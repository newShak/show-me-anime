export const nodeLabel = (node: { name: string; display_name?: string | null }) => {
  const custom = node.display_name?.trim()
  return custom || node.name
}
