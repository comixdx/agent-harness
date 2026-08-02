type Tab = "chat" | "files" | "settings";

interface Props {
  tab: Tab;
  onTab: (tab: Tab) => void;
  connected: boolean;
}

const TABS: { id: Tab; label: string; icon: string }[] = [
  { id: "chat", label: "Chat", icon: "\u{1F4AC}" },
  { id: "files", label: "Files", icon: "\u{1F4C1}" },
  { id: "settings", label: "Settings", icon: "\u{2699}" },
];

export default function Sidebar({ tab, onTab, connected }: Props) {
  return (
    <nav className="sidebar">
      <div className="sidebar-brand">Harness</div>
      {TABS.map((t) => (
        <button
          key={t.id}
          className={`sidebar-tab${tab === t.id ? " active" : ""}`}
          onClick={() => onTab(t.id)}
        >
          <span className="sidebar-icon">{t.icon}</span>
          {t.label}
        </button>
      ))}
      <div className="sidebar-status">
        <span className={`status-dot${connected ? " on" : ""}`} />
        {connected ? "Connected" : "Connecting…"}
      </div>
    </nav>
  );
}
