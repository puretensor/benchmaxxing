// A decorative field of 64 strands. Draw only on resize or pointer movement.
(() => {
  const canvas = document.getElementById("wave");
  if (!canvas || document.body.classList.contains("cap")) return;
  const ctx = canvas.getContext("2d");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let tilt = 0, target = 0, pending = false;
  const bell = x => Math.exp(-x * x);

  function draw() {
    pending = false;
    const {width, height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const scale = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    ctx.scale(width * scale / 900, height * scale / 480);
    tilt += (target - tilt) * 0.12;
    let seed = 64;
    function random() {
      seed = (1664525 * seed + 1013904223) >>> 0;
      return seed / 4294967296;
    }
    for (let row = 0; row < 64; row++) {
      const z = row / 63;
      const phase = (z - 0.5) * tilt;
      const r = 0.97 + 0.81 * z;
      ctx.fillStyle = `rgb(${Math.round(50 - z * 36)}, ${Math.round(113 - z * 54)}, 255)`;
      for (let i = -35; i < 220; i++) {
        const x = i * 5.05 + 102 * z + 16 * Math.sin(z * 5.8);
        const t = x / 900;
        const y = 268 + 155 * (z - .5)
          + 47 * Math.sin(8 * t + 5.4 * z + phase) + 19 * Math.sin(12 * t - 5.7 * z)
          - 109 * bell((t - .61 + .29 * z - .03 * phase) / .158)
          + 89 * bell((t - .79 + .16 * z) / .143)
          - 162 * bell((t - 1.03 + .12 * z) / .18);
        const strength = Math.min(1, Math.max(0, (t - .026) * 3.5));
        ctx.globalAlpha = (.68 + .32 * z) * strength ** 1.75;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, 2 * Math.PI);
        ctx.fill();
        if (random() < .24) {
          const drift = random() ** 2;
          ctx.globalAlpha = (.55 - .38 * drift) * strength;
          ctx.beginPath();
          ctx.arc(x + 24 * random() - 12, y + (random() - .5) * (drift * 260 + 30), .45 + random() * .92, 0, 2 * Math.PI);
          ctx.fill();
        }
      }
    }
    if (Math.abs(tilt - target) > .005) schedule();
  }
  function schedule() {
    if (!pending) { pending = true; requestAnimationFrame(draw); }
  }
  new ResizeObserver(schedule).observe(canvas);
  canvas.onpointermove = e => {
    if (still.matches || e.pointerType !== "mouse") return;
    target = e.offsetY / canvas.clientHeight - .5;
    schedule();
  };
  canvas.onpointerleave = () => { target = 0; schedule(); };
})();
