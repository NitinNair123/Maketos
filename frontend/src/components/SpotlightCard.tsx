"use client";

import type { CSSProperties, KeyboardEvent, MouseEvent, ReactNode } from "react";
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
  accentColor = "rgba(125, 211, 252, 0.16)",
  onClick,
  role,
  tabIndex,
}: SpotlightCardProps) {
  const cardRef = useRef<HTMLDivElement>(null);
  const spacePressedRef = useRef<boolean>(false);

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const el = cardRef.current;
    if (!el || typeof window === "undefined") return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) return;
    if (!window.matchMedia?.("(hover: hover) and (pointer: fine)")?.matches) return;

    const rect = el.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    el.style.setProperty("--mx", `${x}px`);
    el.style.setProperty("--my", `${y}px`);

    const px = x / Math.max(1, rect.width) - 0.5;
    const py = y / Math.max(1, rect.height) - 0.5;
    const rotY = px * 7; // max ±3.5°
    const rotX = -py * 7; // max ±3.5°
    el.style.transform = `perspective(1100px) rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) translateY(-2px)`;
  };

  const handleMouseLeave = () => {
    const el = cardRef.current;
    if (!el) return;
    el.style.transform = "";
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!onClick || e.target !== e.currentTarget) return;
    if (e.key === "Enter") {
      e.preventDefault();
      if (!e.repeat) onClick();
    } else if (e.key === " " || e.key === "Spacebar") {
      e.preventDefault();
      spacePressedRef.current = true;
    }
  };

  const handleKeyUp = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!onClick || e.target !== e.currentTarget) return;
    if ((e.key === " " || e.key === "Spacebar") && spacePressedRef.current) {
      spacePressedRef.current = false;
      e.preventDefault();
      onClick();
    }
  };

  const handleBlur = () => {
    spacePressedRef.current = false;
  };

  const isInteractive = Boolean(onClick);
  const style = {
    "--spotlight-color": accentColor,
    transformStyle: "preserve-3d",
  } as CSSProperties;

  return (
    <div
      ref={cardRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      onClick={onClick}
      onKeyDown={isInteractive ? handleKeyDown : undefined}
      onKeyUp={isInteractive ? handleKeyUp : undefined}
      onBlur={isInteractive ? handleBlur : undefined}
      role={isInteractive ? role ?? "button" : role}
      tabIndex={isInteractive ? tabIndex ?? 0 : tabIndex}
      style={style}
      className={`spotlight-card surface-card rounded-2xl border transition-[transform,border-color,box-shadow,background-color] duration-200 ease-out focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 focus-visible:ring-2 focus-visible:ring-sky-400/70 has-[:focus-visible]:border-sky-300/75 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-sky-400/80 ${
        isInteractive ? "cursor-pointer" : ""
      } ${
        active
          ? "border-sky-300/60 bg-sky-400/[0.12] shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_14px_34px_-14px_rgba(14,165,233,0.4)] ring-1 ring-sky-300/25"
          : "border-slate-400/20 hover:border-sky-200/35"
      } ${className}`}
    >
      {children}
    </div>
  );
}
