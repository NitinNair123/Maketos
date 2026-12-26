"use client";

import type { CSSProperties, MouseEvent, ReactNode } from "react";

interface SpotlightCardProps {
  children: ReactNode;
  className?: string;
  active?: boolean;
  accentColor?: string;
  onClick?: () => void;
  role?: string;
  tabIndex?: number;
}

export function SpotlightCard({
  children,
  className = "",
  active = false,
  accentColor = "rgba(125, 211, 252, 0.24)",
  onClick,
  role,
  tabIndex,
}: SpotlightCardProps) {
  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", `${e.clientX - rect.left}px`);
    e.currentTarget.style.setProperty("--my", `${e.clientY - rect.top}px`);
  };

  const style = {
    "--spotlight-color": accentColor,
  } as CSSProperties;

  return (
    <div
      onMouseMove={handleMouseMove}
      onClick={onClick}
      role={role}
      tabIndex={tabIndex}
      style={style}
      className={`spotlight-card liquid-glass-subtle rounded-2xl border transition-all duration-200 hover:-translate-y-0.5 ${
        active
          ? "border-sky-300/60 bg-sky-400/[0.14] shadow-[inset_0_1px_0_rgba(255,255,255,0.34),0_0_28px_rgba(56,189,248,0.24)]"
          : "border-sky-200/[0.16] hover:border-sky-200/[0.34]"
      } ${className}`}
    >
      {children}
    </div>
  );
}
