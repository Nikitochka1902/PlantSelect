import AdminWorkspace from "./AdminWorkspace";
import { Gardens, Preferences, History } from "./BuyerWorkspace";
import ExpertWorkspace from "./ExpertWorkspace";
import type { WorkspaceUser } from "./workspaceShared";
import "./workspace.css";

const sections = [
  ["gardens", "Участки", "BUYER"], ["preferences", "Пресеты", "BUYER"], ["history", "История", "BUYER"],
  ["expert", "Экспертные оценки", "EXPERT"], ["admin", "Управление", "ADMIN"],
];

export default function Workspace({user, section}: {user: WorkspaceUser; section: string}) {
  return <section className="workspace">
    <nav className="panel workspace-nav" aria-label="Кабинет">
      {sections.filter(([, , role]) => user.roles.includes(role)).map(([id, label]) =>
        <a key={id} href={"#" + id} aria-current={section === id ? "page" : undefined}>{label}</a>)}
    </nav>
    <div className="workspace-content">
      {section === "gardens" && <Gardens />}
      {section === "preferences" && <Preferences />}
      {section === "history" && <History />}
      {section === "expert" && <ExpertWorkspace user={user} />}
      {section === "admin" && <AdminWorkspace user={user} />}
    </div>
  </section>;
}
