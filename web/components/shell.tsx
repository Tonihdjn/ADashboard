"use client";

import clsx from "clsx";
import { BarChart3, FileText, Layers, LayoutDashboard, LogOut, PanelLeftClose, PanelLeftOpen, Sparkles, UploadCloud, Users } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { clearAuth, getUser, isPublicPath, type User } from "@/lib/auth";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/chat", label: "Chatbot", icon: Sparkles },
  { href: "/artifacts", label: "Artifacts", icon: Layers },
  { href: "/upload", label: "Upload", icon: UploadCloud },
  { href: "/sop", label: "SOP", icon: FileText },
  { href: "/reports", label: "Reports", icon: BarChart3 },
  { href: "/customers", label: "Customers", icon: Users },
];

const COLLAPSE_KEY = "adash.sidebar.collapsed";

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("") || "?";
}

function logout() {
  clearAuth();
  window.location.assign("/login");
}

/** The only navigation: labels from md up unless collapsed (remembered), icons only on small screens. */
export function Sidebar({ user }: { user: User | null }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => setCollapsed(localStorage.getItem(COLLAPSE_KEY) === "1"), []);
  const toggle = () =>
    setCollapsed((v) => {
      localStorage.setItem(COLLAPSE_KEY, v ? "0" : "1");
      return !v;
    });
  // Labels show from md up, unless the sidebar is collapsed to icons.
  const label = collapsed ? "hidden" : "hidden md:inline";

  return (
    <aside
      className={clsx(
        "sticky top-3 flex h-[calc(100vh-1.5rem)] w-[62px] shrink-0 flex-col gap-1 rounded-card bg-surface px-2 py-3 shadow-card transition-[width] duration-200 sm:top-5 sm:h-[calc(100vh-2.5rem)]",
        !collapsed && "md:w-[220px] md:px-3",
      )}
    >
      <Link href="/" className="mb-3 flex items-center gap-2.5 px-1.5 py-1">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-2xl bg-accent text-white shadow-sm">
          <Sparkles className="h-[18px] w-[18px]" strokeWidth={2.4} />
        </span>
        <span className={clsx("text-[15px] font-semibold tracking-tight", label)}>ADashboard</span>
      </Link>

      <nav className="flex flex-col gap-1" aria-label="Main">
        {NAV.map((item) => {
          const Icon = item.icon;
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              title={item.label}
              aria-current={active ? "page" : undefined}
              className={clsx(
                "flex h-10 items-center gap-3 rounded-full px-3 text-[13px] font-medium transition-colors",
                active ? "bg-ink text-white shadow-sm" : "text-ink/60 hover:bg-black/[0.05] hover:text-ink",
              )}
            >
              <Icon className="h-[18px] w-[18px] shrink-0" />
              <span className={label}>{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto flex flex-col gap-1 border-t border-line pt-3">
        <button
          type="button"
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
          onClick={toggle}
          className="hidden h-10 items-center gap-3 rounded-full px-3 text-[13px] font-medium text-ink/60 transition-colors hover:bg-black/[0.05] hover:text-ink md:flex"
        >
          {collapsed ? <PanelLeftOpen className="h-[18px] w-[18px] shrink-0" /> : <PanelLeftClose className="h-[18px] w-[18px] shrink-0" />}
          <span className={label}>Collapse</span>
        </button>
        <div className="flex items-center gap-2.5 px-1.5 py-1">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-gradient-to-br from-accent to-[#8f2f0c] text-[11px] font-semibold text-white">
            {initials(user?.name ?? "")}
          </span>
          <div className={clsx("min-w-0 leading-tight", collapsed ? "hidden" : "hidden md:block")}>
            <p className="truncate text-[12.5px] font-semibold">{user?.name ?? "â€¦"}</p>
            <p className="truncate text-[10.5px] text-muted">{user ? `@${user.username}` : ""}</p>
          </div>
        </div>
        <button
          type="button"
          title="Log out"
          aria-label="Log out"
          onClick={logout}
          className="flex h-10 items-center gap-3 rounded-full px-3 text-[13px] font-medium text-ink/60 transition-colors hover:bg-black/[0.05] hover:text-ink"
        >
          <LogOut className="h-[18px] w-[18px] shrink-0" />
          <span className={label}>Log out</span>
        </button>
      </div>
    </aside>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isPublic = isPublicPath(pathname);
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    if (isPublic) return;
    setUser(getUser());
    // A missing or expired token answers 401, and the api helper sends the user to /login.
    api
      .me()
      .then((r) => setUser(r.user))
      .catch(() => undefined);
  }, [isPublic]);

  // Login and published links (viewed without an account) render without the app chrome.
  if (pathname === "/login") return <>{children}</>;
  if (isPublic) return <div className="min-h-screen bg-canvas p-3 sm:p-5">{children}</div>;

  return (
    <div className="min-h-screen bg-canvas p-3 sm:p-5">
      <div className="mx-auto flex max-w-[1500px] items-start gap-4">
        <Sidebar user={user} />
        <main className="min-w-0 flex-1 animate-fade-up">{children}</main>
      </div>
    </div>
  );
}
