// Draws a layout (layouts.ts): the panes with their title bars, and the splitters between them
// (react-resizable-panels). The panes are empty: each one registers its body in `slots`, and App.tsx
// places the view over it (Pinned.tsx). Splitter positions are remembered per layout in this browser;
// double-click a splitter to put it back.

import { useEffect, useRef, useState } from 'react'
import { Group, Panel, Separator, useDefaultLayout } from 'react-resizable-panels'
import { PANES, type Layout, type LayoutNode, type PaneId, type Split } from './layouts'
import type { Slots } from './Pinned'

const STORAGE_PREFIX = 'h2-doctor.layout.'

export function Workspace({ layout, slots }: { layout: Layout; slots: Slots }) {
  // Fades in (the views glide into place over it, Pinned.tsx): one frame see-through, then opaque.
  const [shown, setShown] = useState(false)
  useEffect(() => {
    const raf = requestAnimationFrame(() => setShown(true))
    return () => cancelAnimationFrame(raf)
  }, [])
  if (!layout.root) return null
  return (
    <div className={`absolute inset-0 bg-bar p-2 transition-opacity duration-300 ${shown ? 'opacity-100' : 'opacity-0'}`}>
      <Node node={layout.root} path={layout.id} slots={slots} />
    </div>
  )
}

function Node({ node, path, slots }: { node: LayoutNode; path: string; slots: Slots }) {
  return typeof node === 'string' ? <Pane id={node} slots={slots} /> : <SplitView split={node} path={path} slots={slots} />
}

function SplitView({ split, path, slots }: { split: Split; path: string; slots: Slots }) {
  // One saved layout per split, named by where it sits in the tree (e.g. "diagnose.1": the second
  // part of Diagnose's top split), so each split keeps its own sizes.
  const saved = useDefaultLayout({ id: STORAGE_PREFIX + path, storage: localStorage })
  return (
    <Group
      orientation={split.split === 'row' ? 'horizontal' : 'vertical'}
      defaultLayout={saved.defaultLayout}
      onLayoutChange={slots.moved} // while dragging: the views follow their panes
      onLayoutChanged={saved.onLayoutChanged} // when done: remembered
      className="size-full"
    >
      {split.parts.map((part, i) => [
        i > 0 && <Splitter key={`s${i}`} direction={split.split} />,
        <Panel key={`p${i}`} id={`p${i}`} defaultSize={`${part.size}`} minSize="10" className="size-full">
          <Node node={part.node} path={`${path}.${i}`} slots={slots} />
        </Panel>,
      ])}
    </Group>
  )
}

/** The gap between two panes: invisible until hovered, then a thin line; brighter while dragged. */
function Splitter({ direction }: { direction: Split['split'] }) {
  return (
    <Separator
      className={`group grid place-items-center ${direction === 'row' ? 'w-2' : 'h-2'}`}
    >
      <span
        className={`rounded-full bg-transparent transition-colors
          group-data-[separator=hover]:bg-on-surface/25 group-data-[separator=active]:bg-on-surface/60
          ${direction === 'row' ? 'h-10 w-[3px]' : 'h-[3px] w-10'}`}
      />
    </Separator>
  )
}

/** One pane: a title bar and an empty body that App.tsx's view is placed over. */
function Pane({ id, slots }: { id: PaneId; slots: Slots }) {
  const { title, Icon } = PANES[id]
  const body = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const element = body.current!
    slots.set(id, element)
    const observer = new ResizeObserver(() => slots.moved())
    observer.observe(element)
    return () => {
      observer.disconnect()
      if (slots.get(id) === element) slots.set(id, null)
    }
  }, [id, slots])

  return (
    // A visible border and a title bar in a tint of its own, so each pane reads as one box with a name.
    <div className="flex size-full flex-col overflow-hidden rounded-sm border border-on-surface/15 bg-panel shadow-sm">
      <div className="flex flex-none items-center gap-2 border-b border-on-surface/10 bg-tint px-3 py-2">
        <Icon className="size-4 flex-none text-placeholder" weight="fill" aria-hidden />
        <h3 className="m-0 truncate text-sm font-medium text-on-surface">{title}</h3>
      </div>
      <div ref={body} className="min-h-0 flex-1" />
    </div>
  )
}
