"use client";

import { useEffect, useRef } from "react";

interface Hero3DOrbProps {
  size?: number;
  className?: string;
}

export function Hero3DOrb({ size = 240, className = "" }: Hero3DOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(size * dpr);
    canvas.height = Math.floor(size * dpr);
    canvas.style.width = `${size}px`;
    canvas.style.height = `${size}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Precompute Fibonacci sphere lattice points
    const numPoints = 150;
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
        phase: i * 0.17,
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

    window.addEventListener("mousemove", onMove, { passive: true });

    const cx = size / 2;
    const cy = size / 2;
    const R = size * 0.34;

    const render = (ms: number) => {
      const t = ms * 0.001;
      mx += (tmx - mx) * 0.06;
      my += (tmy - my) * 0.06;

      ctx.clearRect(0, 0, size, size);

      // Luminous inner translucent core
      const coreGrad = ctx.createRadialGradient(
        cx - R * 0.25,
        cy - R * 0.28,
        R * 0.08,
        cx,
        cy,
        R * 1.45
      );
      coreGrad.addColorStop(0, "rgba(255, 255, 255, 0.34)");
      coreGrad.addColorStop(0.32, "rgba(125, 211, 252, 0.22)");
      coreGrad.addColorStop(0.68, "rgba(14, 165, 233, 0.12)");
      coreGrad.addColorStop(1, "rgba(6, 24, 46, 0)");
      ctx.beginPath();
      ctx.arc(cx, cy, R * 1.45, 0, Math.PI * 2);
      ctx.fillStyle = coreGrad;
      ctx.fill();

      // Frosted outer glass shell ring
      ctx.beginPath();
      ctx.arc(cx, cy, R * 1.04, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(224, 242, 254, 0.28)";
      ctx.lineWidth = 1.2;
      ctx.stroke();

      // Rotating 3D meridian ellipses
      for (let m = 0; m < 3; m++) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(t * (0.28 + m * 0.12) * (m % 2 === 0 ? 1 : -1) + mx * 0.4);
        ctx.beginPath();
        ctx.ellipse(0, 0, R * (0.98 + m * 0.14), R * (0.34 + m * 0.08), m * 0.85, 0, Math.PI * 2);
        ctx.strokeStyle =
          m === 0
            ? "rgba(255, 255, 255, 0.26)"
            : m === 1
            ? "rgba(125, 211, 252, 0.24)"
            : "rgba(103, 232, 249, 0.18)";
        ctx.lineWidth = 1;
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
        const pulse = 1 + Math.sin(t * 2.2 + p.phase) * 0.05;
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
        const alpha = 0.14 + norm * 0.82;
        const dotR = (0.8 + norm * 1.9) * pt.persp * 0.85;
        ctx.beginPath();
        ctx.arc(pt.sx, pt.sy, dotR, 0, Math.PI * 2);
        ctx.fillStyle =
          norm > 0.72
            ? `rgba(255, 255, 255, ${alpha.toFixed(3)})`
            : `rgba(125, 211, 252, ${alpha.toFixed(3)})`;
        ctx.fill();
      }

      if (!prefersReduced) {
        rafId = requestAnimationFrame(render);
      }
    };

    rafId = requestAnimationFrame(render);
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("mousemove", onMove);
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
