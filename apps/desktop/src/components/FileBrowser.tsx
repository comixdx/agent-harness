import { useEffect, useState } from "react";
import type { DirEntry, ServerEvent } from "../types";
import type { HarnessClient } from "../ws";

interface Props {
  client: HarnessClient;
}

interface TreeNodeProps {
  entry: DirEntry;
  depth: number;
  childrenMap: Record<string, DirEntry[]>;
  expanded: Set<string>;
  selected: string | null;
  onToggle: (entry: DirEntry) => void;
  onSelect: (entry: DirEntry) => void;
}

function TreeNode({ entry, depth, childrenMap, expanded, selected, onToggle, onSelect }: TreeNodeProps) {
  const isOpen = expanded.has(entry.path);
  const kids = childrenMap[entry.path];
  return (
    <div>
      <div
        className={`tree-row${selected === entry.path ? " selected" : ""}`}
        style={{ paddingLeft: `${depth * 16 + 8}px` }}
        onClick={() => (entry.is_dir ? onToggle(entry) : onSelect(entry))}
      >
        <span className="tree-icon">{entry.is_dir ? (isOpen ? "▾" : "▸") : "·"}</span>
        {entry.name}
      </div>
      {entry.is_dir &&
        isOpen &&
        kids?.map((child) => (
          <TreeNode
            key={child.path}
            entry={child}
            depth={depth + 1}
            childrenMap={childrenMap}
            expanded={expanded}
            selected={selected}
            onToggle={onToggle}
            onSelect={onSelect}
          />
        ))}
    </div>
  );
}

export default function FileBrowser({ client }: Props) {
  const [root, setRoot] = useState<DirEntry[]>([]);
  const [dirChildren, setDirChildren] = useState<Record<string, DirEntry[]>>({});
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [content, setContent] = useState<string>("");
  const [truncated, setTruncated] = useState(false);

  useEffect(() => {
    const off = client.onEvent((event: ServerEvent) => {
      if (event.type === "dir_listing") {
        if (event.path === ".") setRoot(event.entries);
        else setDirChildren((prev) => ({ ...prev, [event.path]: event.entries }));
      } else if (event.type === "file_content") {
        setContent(event.content);
        setTruncated(event.truncated);
      }
    });
    client.listDir(".");
    return off;
  }, [client]);

  function toggle(entry: DirEntry) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(entry.path)) next.delete(entry.path);
      else next.add(entry.path);
      return next;
    });
    if (!dirChildren[entry.path]) client.listDir(entry.path);
  }

  function select(entry: DirEntry) {
    setSelected(entry.path);
    client.readFile(entry.path);
  }

  return (
    <div className="file-browser">
      <div className="tree">
        {root.map((entry) => (
          <TreeNode
            key={entry.path}
            entry={entry}
            depth={0}
            childrenMap={dirChildren}
            expanded={expanded}
            selected={selected}
            onToggle={toggle}
            onSelect={select}
          />
        ))}
      </div>
      <div className="preview">
        {selected ? (
          <>
            <div className="preview-path">{selected}</div>
            {truncated && <div className="preview-truncated">(truncated preview)</div>}
            <pre className="preview-content">{content}</pre>
          </>
        ) : (
          <div className="preview-empty">Select a file to preview it.</div>
        )}
      </div>
    </div>
  );
}
