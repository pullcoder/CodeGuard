export interface TreeNode {
  name: string
  path: string
  depth: number
  isDir: boolean
  fileId?: string
}

/** 경로 목록을 디렉터리 우선 정렬된 평탄한 트리로 변환한다. */
export function buildTree(files: { id: string; path: string }[]): TreeNode[] {
  interface Dir {
    dirs: Map<string, Dir>
    files: { name: string; id: string }[]
  }
  const root: Dir = { dirs: new Map(), files: [] }
  for (const f of files) {
    const parts = f.path.split('/')
    let cur = root
    for (const part of parts.slice(0, -1)) {
      if (!cur.dirs.has(part)) cur.dirs.set(part, { dirs: new Map(), files: [] })
      cur = cur.dirs.get(part)!
    }
    cur.files.push({ name: parts.at(-1)!, id: f.id })
  }
  const out: TreeNode[] = []
  const walk = (dir: Dir, prefix: string, depth: number) => {
    for (const [name, sub] of [...dir.dirs].sort(([a], [b]) => a.localeCompare(b))) {
      const path = prefix ? `${prefix}/${name}` : name
      out.push({ name, path, depth, isDir: true })
      walk(sub, path, depth + 1)
    }
    for (const f of [...dir.files].sort((a, b) => a.name.localeCompare(b.name))) {
      out.push({ name: f.name, path: prefix ? `${prefix}/${f.name}` : f.name, depth, isDir: false, fileId: f.id })
    }
  }
  walk(root, '', 0)
  return out
}
