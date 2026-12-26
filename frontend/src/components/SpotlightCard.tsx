"use client";

import type { CSSProperties, MouseEvent, ReactNode } from "react";
import { useRef } from "react";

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
  accentColor = "rgba(186, 230, 253, 0.24)",
  onClick,
  role,
  tabIndex,
}: SpotlightCardProps) {
  const cardRef = useRef<HTMLDivElement>(null);

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const el = cardRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    el.style.setProperty("--mx", `${x}px`);
    el.style.setProperty("--my", `${y}px`);

    const px = x / Math.max(1, rect.width) - 0.5;
    const py = y / Math.max(1, rect.height) - 0.5;
    const rotY = px * 8;
    const rotX = -py * 8;
    el.style.transform = `perspective(1000px) rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) translateY(-2px)`;
  };

  const handleMouseLeave = () => {
    const el = cardRef.current;
    if (!el) return;
    el.style.transform = "perspective(1000px) rotateX(0deg) rotateY(0deg) translateY(0px)";
  };

  const style = {
    "--spotlight-color": accentColor,
    transformStyle: "preserve-3d",
    willChange: "transform",
  } as CSSProperties;

  return (
    <div
      ref={cardRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      onClick={onClick}
      role={role}
      tabIndex={tabIndex}
      style={style}
      className={`spotlight-card liquid-glass-subtle rounded-2xl border transition-[transform,border-color,box-shadow,background-color] duration-200 ease-out ${
        active
          ? "border-white/55 bg-sky-300/[0.16] shadow-[inset_0_1px_0_rgba(255,255,255,0.45),0_18px_40px_-14px_rgba(56,189,248,0.38)]"
          : "border-sky-200/[0.18] hover:border-white/35"
      } ${className}`}
    >
      {children}
    </div>
  );
}
