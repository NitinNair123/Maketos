"use client";

import { useEffect, useRef } from "react";

export function LiquidSkyBackdrop() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    let rafId = 0;
    let width = 0;
    let height = 0;
    let mouseX = 0;
    let mouseY = 0;
    let targetMouseX = 0;
    let targetMouseY = 0;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const onMouseMove = (e: MouseEvent) => {
      targetMouseX = (e.clientX / Math.max(1, width) - 0.5) * 2;
      targetMouseY = (e.clientY / Math.max(1, height) - 0.5) * 2;
    };

    resize();
    window.addEventListener("resize", resize, { passive: true });
    window.addEventListener("mousemove", onMouseMove, { passive: true });

    const cols = 38;
    const rows = 26;

    const drawFrame = (timeMs: number) => {
      const t = timeMs * 0.0007;
      mouseX += (targetMouseX - mouseX) * 0.05;
      mouseY += (targetMouseY - mouseY) * 0.05;

      ctx.clearRect(0, 0, width, height);

      // Horizon & camera projection parameters
      const fov = Math.min(width, height) * 0.72;
      const horizonY = height * 0.42 + mouseY * 22;
      const camYaw = mouseX * 0.14;
      const cosY = Math.cos(camYaw);
      const sinY = Math.sin(camYaw);

      // Draw subtle 3D rotating orbital wireframe rings in the far background
      ctx.save();
      const cx = width * 0.5 + mouseX * 18;
      const cy = height * 0.36 + mouseY * 14;
      const baseR = Math.min(width, height) * 0.38;
      for (let rIdx = 0; rIdx < 2; rIdx++) {
        const tilt = (rIdx === 0 ? 0.36 : -0.28) + Math.sin(t * 0.8 + rIdx) * 0.08;
        const rot = t * (rIdx === 0 ? 0.25 : -0.18);
        ctx.beginPath();
        const segs = 72;
        for (let i = 0; i <= segs; i++) {
          const a = (i / segs) * Math.PI * 2;
          const x0 = Math.cos(a) * baseR * (1 + rIdx * 0.26);
          const y0 = Math.sin(a) * baseR * (1 + rIdx * 0.26) * tilt;
          const rx = x0 * Math.cos(rot) - y0 * Math.sin(rot);
          const ry = x0 * Math.sin(rot) + y0 * Math.cos(rot);
          if (i === 0) ctx.moveTo(cx + rx, cy + ry);
          else ctx.lineTo(cx + rx, cy + ry);
        }
        ctx.strokeStyle =
          rIdx === 0 ? "rgba(186, 230, 253, 0.09)" : "rgba(103, 232, 249, 0.06)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      ctx.restore();

      // 3D perspective undulating wave-grid (smooth acoustic horizon)
      const projected: Array<Array<{ x: number; y: number; depth: number; alpha: number; wave: number }>> = [];
      for (let rz = 0; rz < rows; rz++) {
        const rowPts: Array<{ x: number; y: number; depth: number; alpha: number; wave: number }> = [];
        const zWorld = 1.4 + rz * 0.58;
        const depthFade = 1 - rz / rows;
        for (let rx = 0; rx < cols; rx++) {
          const xNorm = rx / (cols - 1) - 0.5;
          const xWorld = xNorm * 22;
          const wave =
            Math.sin(xWorld * 0.52 + t * 1.6 + rz * 0.28) * 0.72 +
            Math.cos(zWorld * 0.55 - t * 1.2 + xWorld * 0.2) * 0.56;
          const yWorld = 2.8 + wave;

          const rxRot = xWorld * cosY - zWorld * sinY;
          const rzRot = xWorld * sinY + zWorld * cosY;
          const scale = fov / Math.max(1.2, rzRot + 2.2);
          const sx = width * 0.5 + rxRot * scale * 0.14;
          const sy = horizonY + yWorld * scale * 0.24;
          rowPts.push({
            x: sx,
            y: sy,
            depth: zWorld,
            alpha: Math.max(0, Math.min(1, depthFade * (0.28 + (wave + 1.2) * 0.2))),
            wave,
          });
        }
        projected.push(rowPts);
      }

      // Draw translucent horizon grid lines
      ctx.lineWidth = 0.85;
      for (let rz = 0; rz < rows; rz++) {
        ctx.beginPath();
        const rowPts = projected[rz];
        for (let rx = 0; rx < cols; rx++) {
          const p = rowPts[rx];
          if (rx === 0) ctx.moveTo(p.x, p.y);
          else ctx.lineTo(p.x, p.y);
        }
        const a = Math.max(0.02, (1 - rz / rows) * 0.15);
        ctx.strokeStyle = `rgba(125, 211, 252, ${a.toFixed(3)})`;
        ctx.stroke();
      }

      // Draw glowing depth-sorted wave nodes
      for (let rz = 0; rz < rows; rz++) {
        const rowPts = projected[rz];
        for (let rx = 0; rx < cols; rx++) {
          const p = rowPts[rx];
          const size = Math.max(0.9, (1 - rz / rows) * 2.6 + (p.wave > 0.3 ? 0.5 : 0));
          ctx.beginPath();
          ctx.arc(p.x, p.y, size, 0, Math.PI * 2);
          ctx.fillStyle =
            p.wave > 0.45
              ? `rgba(224, 242, 254, ${(p.alpha * 0.95).toFixed(3)})`
              : `rgba(56, 189, 248, ${(p.alpha * 0.72).toFixed(3)})`;
          ctx.fill();
        }
      }

      if (!prefersReduced && !document.hidden) {
        rafId = requestAnimationFrame(drawFrame);
      }
    };

    const onVisibilityChange = () => {
      if (!document.hidden && !prefersReduced) {
        cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(drawFrame);
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    rafId = requestAnimationFrame(drawFrame);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, []);

  return (
    <div
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none"
      aria-hidden="true"
    >
      {/* Serene deep sky-ocean atmospheric gradient */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 95% 65% at 50% -10%, rgba(56, 189, 248, 0.34), transparent 62%), radial-gradient(ellipse 70% 55% at 90% 18%, rgba(125, 211, 252, 0.22), transparent 58%), radial-gradient(ellipse 65% 50% at 8% 82%, rgba(45, 212, 191, 0.16), transparent 60%), linear-gradient(165deg, #06182e 0%, #0a2a4f 45%, #0e3b6b 78%, #061930 100%)",
        }}
      />

      {/* Interactive 3D particle wave-grid & orbital rings */}
      <canvas ref={canvasRef} className="absolute inset-0 h-full w-full" />

      {/* Gentle top luminous vignette for text readability */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "linear-gradient(180deg, rgba(6, 24, 46, 0.25) 0%, rgba(6, 24, 46, 0.0) 40%, rgba(6, 24, 46, 0.38) 100%)",
        }}
      />
    </div>
  );
}
