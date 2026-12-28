"use client";

import { useEffect, useRef } from "react";

type OrbTone = "sky" | "emerald" | "rose" | "cyan" | "amber";

interface Hero3DOrbProps {
  size?: number;
  className?: string;
  active?: boolean;
  intensity?: number;
  tone?: OrbTone;
}

const ORB_PALETTES: Record<
  OrbTone,
  { core: string; mid: string; outer: string; rim: string; dot: string; ring: string }
> = {
  sky: {
    core: "rgba(255, 255, 255, 0.36)",
    mid: "rgba(125, 211, 252, 0.24)",
    outer: "rgba(14, 165, 233, 0.14)",
    rim: "rgba(224, 242, 254, 0.32)",
    dot: "125, 211, 252",
    ring: "186, 230, 253",
  },
  emerald: {
    core: "rgba(236, 253, 245, 0.36)",
    mid: "rgba(52, 211, 153, 0.26)",
    outer: "rgba(16, 185, 129, 0.14)",
    rim: "rgba(167, 243, 208, 0.35)",
    dot: "110, 231, 183",
    ring: "167, 243, 208",
  },
  rose: {
    core: "rgba(255, 241, 242, 0.36)",
    mid: "rgba(251, 113, 133, 0.28)",
    outer: "rgba(244, 63, 94, 0.15)",
    rim: "rgba(254, 205, 211, 0.35)",
    dot: "253, 164, 175",
    ring: "254, 205, 211",
  },
  cyan: {
    core: "rgba(236, 254, 255, 0.38)",
    mid: "rgba(34, 211, 238, 0.28)",
    outer: "rgba(6, 182, 212, 0.14)",
    rim: "rgba(165, 243, 252, 0.38)",
    dot: "103, 232, 249",
    ring: "165, 243, 252",
  },
  amber: {
    core: "rgba(255, 251, 235, 0.36)",
    mid: "rgba(251, 191, 36, 0.26)",
    outer: "rgba(245, 158, 11, 0.14)",
    rim: "rgba(253, 230, 138, 0.35)",
    dot: "252, 211, 77",
    ring: "253, 230, 138",
  },
};

export function Hero3DOrb({
  size = 240,
  className = "",
  active = false,
  intensity = 0,
  tone = "sky",
}: Hero3DOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef({ active, intensity, tone });
  stateRef.current = { active, intensity, tone };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    const canHover =
      typeof window !== "undefined" &&
      window.matchMedia?.("(hover: hover) and (pointer: fine)")?.matches;
    const isNarrow = typeof window !== "undefined" && window.innerWidth < 640;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(size * dpr);
    canvas.height = Math.floor(size * dpr);
    canvas.style.width = `${size}px`;
    canvas.style.height = `${size}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Precompute Fibonacci sphere lattice points (lighter density on mobile)
    const numPoints = isNarrow ? (size >= 150 ? 96 : 64) : size >= 150 ? 150 : 96;
    const points: Array<{ x: number; y: number; z: number; phase: number }> = [];
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < numPoints; i++) {
      const y = 1 - (i / (numPoints - 1)) * 2;
      const radius = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = goldenAngle * i;
      points.push({
        x: Math.cos(theta) * radius,
        y,
        z: Math.sin(theta) * radius,
        phase: i * 0.19,
      });
    }

    let rafId = 0;
    let mx = 0;
    let my = 0;
    let tmx = 0;
    let tmy = 0;

    const onMove = (e: MouseEvent) => {
      const rect = canvas.getBoundingClientRect();
      tmx = Math.max(-1, Math.min(1, ((e.clientX - rect.left) / Math.max(1, rect.width) - 0.5) * 2));
      tmy = Math.max(-1, Math.min(1, ((e.clientY - rect.top) / Math.max(1, rect.height) - 0.5) * 2));
    };

    if (canHover && !prefersReduced) {
      window.addEventListener("mousemove", onMove, { passive: true });
    }

    const cx = size / 2;
    const cy = size / 2;
    const baseR = size * 0.34;

    const render = (ms: number) => {
      const { active: isActive, intensity: rawInt, tone: curTone } = stateRef.current;
      const pal = ORB_PALETTES[curTone] ?? ORB_PALETTES.sky;
      const boost = isActive ? Math.max(0.28, Math.min(1, rawInt || 0.45)) : 0;
      const t = ms * 0.001 * (1 + boost * 0.55);

      mx += (tmx - mx) * 0.06;
      my += (tmy - my) * 0.06;

      ctx.clearRect(0, 0, size, size);

      const R = baseR * (1 + boost * 0.07 + Math.sin(t * 2.4) * (0.015 + boost * 0.03));

      // Luminous inner translucent core
      const coreGrad = ctx.createRadialGradient(
        cx - R * 0.25,
        cy - R * 0.28,
        R * 0.08,
        cx,
        cy,
        R * 1.48
      );
      coreGrad.addColorStop(0, pal.core);
      coreGrad.addColorStop(0.34, pal.mid);
      coreGrad.addColorStop(0.7, pal.outer);
      coreGrad.addColorStop(1, "rgba(6, 24, 46, 0)");
      ctx.beginPath();
      ctx.arc(cx, cy, R * 1.48, 0, Math.PI * 2);
      ctx.fillStyle = coreGrad;
      ctx.fill();

      // Frosted outer glass shell ring
      ctx.beginPath();
      ctx.arc(cx, cy, R * 1.04, 0, Math.PI * 2);
      ctx.strokeStyle = pal.rim;
      ctx.lineWidth = isActive ? 1.5 : 1.15;
      ctx.stroke();

      // Rotating 3D meridian ellipses
      for (let m = 0; m < 3; m++) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(t * (0.28 + m * 0.14) * (m % 2 === 0 ? 1 : -1) + mx * 0.4);
        ctx.beginPath();
        ctx.ellipse(0, 0, R * (0.98 + m * 0.14), R * (0.34 + m * 0.08), m * 0.85, 0, Math.PI * 2);
        const alpha = (m === 0 ? 0.3 : m === 1 ? 0.24 : 0.18) + boost * 0.18;
        ctx.strokeStyle = `rgba(${pal.ring}, ${Math.min(0.85, alpha).toFixed(3)})`;
        ctx.lineWidth = isActive ? 1.25 : 0.95;
        ctx.stroke();
        ctx.restore();
      }

      // Rotate & project 3D Fibonacci acoustic lattice
      const rotY = t * 0.36 + mx * 0.7;
      const rotX = 0.26 + Math.sin(t * 0.5) * 0.14 + my * 0.55;
      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);

      const transformed = points.map((p) => {
        const pulse = 1 + Math.sin(t * (2.2 + boost * 2.0) + p.phase) * (0.045 + boost * 0.095);
        const x0 = p.x * pulse;
        const y0 = p.y * pulse;
        const z0 = p.z * pulse;

        const x1 = x0 * cosY - z0 * sinY;
        const z1 = x0 * sinY + z0 * cosY;
        const y2 = y0 * cosX - z1 * sinX;
        const z2 = y0 * sinX + z1 * cosX;

        const persp = 2.6 / (2.6 - z2 * 0.65);
        return {
          sx: cx + x1 * R * persp,
          sy: cy + y2 * R * persp,
          z: z2,
          persp,
        };
      });

      transformed.sort((a, b) => a.z - b.z);
      for (const pt of transformed) {
        const norm = (pt.z + 1) / 2;
        const alpha = 0.16 + norm * 0.8;
        const dotR = (0.75 + norm * 1.85 + boost * 0.45) * pt.persp * 0.85;
        ctx.beginPath();
        ctx.arc(pt.sx, pt.sy, dotR, 0, Math.PI * 2);
        ctx.fillStyle =
          norm > 0.72
            ? `rgba(255, 255, 255, ${alpha.toFixed(3)})`
            : `rgba(${pal.dot}, ${alpha.toFixed(3)})`;
        ctx.fill();
      }

      if (!prefersReduced && !document.hidden) {
        rafId = requestAnimationFrame(render);
      }
    };

    let inView = false;
    const onVisibilityChange = () => {
      if (document.hidden || !inView) {
        cancelAnimationFrame(rafId);
      } else if (!prefersReduced) {
        cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(render);
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      onVisibilityChange();
    });
    if (prefersReduced) render(0);
    else observer.observe(canvas);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      if (canHover && !prefersReduced) {
        window.removeEventListener("mousemove", onMove);
      }
    };
  }, [size]);

  return (
    <canvas
      ref={canvasRef}
      className={`pointer-events-none select-none ${className}`}
      aria-hidden="true"
    />
  );
}
