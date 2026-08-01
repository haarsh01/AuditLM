"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { KeyEntry } from "@/components/key-entry";
import { ThemeToggle } from "@/components/theme-toggle";
import { useAuth } from "@/lib/auth-context";

const LINKS = [
  { href: "/runs", label: "Runs" },
  { href: "/judges", label: "Judges" },
  { href: "/review-queue", label: "Review queue" },
  { href: "/policies", label: "Policies" },
  { href: "/monitor", label: "Monitor" },
];

export function AppNav() {
  const pathname = usePathname();
  const { hasRole } = useAuth();
  const links = hasRole("admin") ? [...LINKS, { href: "/admin/keys", label: "Admin" }] : LINKS;
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex h-12 max-w-6xl items-center gap-6 px-4">
        <Link href="/runs" className="text-sm font-medium tracking-tight text-foreground">
          AuditLM
        </Link>
        <nav aria-label="Primary" className="flex items-center gap-1">
          {links.map((link) => {
            const active = pathname?.startsWith(link.href);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "rounded-md px-2.5 py-1.5 text-sm transition-colors",
                  active
                    ? "bg-surface-raised text-foreground"
                    : "text-foreground-muted hover:text-foreground"
                )}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-4">
          <KeyEntry />
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
