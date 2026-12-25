/* Icons, block figures and the ground. The shape says what the item is about, the color says the area. */
"use strict";
const LINES = {
  check: "M5 12.5l4.5 4.5L19 7.5", clock: "M20 12a8 8 0 11-16 0 8 8 0 0116 0zM12 7.5V12l3 2",
  calendar: "M6 5.5h12a2 2 0 012 2v10a2 2 0 01-2 2H6a2 2 0 01-2-2v-10a2 2 0 012-2zM4 10h16M8.5 3.5v4M15.5 3.5v4",
  people: "M12 8.5a3 3 0 11-6 0 3 3 0 016 0zM3.5 19c.5-3.5 2.6-5 5.5-5s5 1.5 5.5 5M15.5 6a3 3 0 010 5.5M17 14.3c2 .6 3.2 2.1 3.5 4.7", back: "M9 6l-4.5 4.5L9 15M5 10.5h9a5 5 0 010 10h-3",
  phone: "M6.5 4h3l1.5 4-2 1.5a11 11 0 005.5 5.5l1.5-2 4 1.5v3a1.5 1.5 0 01-1.6 1.5A15.5 15.5 0 015 5.6 1.5 1.5 0 016.5 4z",
  out: "M10 6H6a1 1 0 00-1 1v11a1 1 0 001 1h11a1 1 0 001-1v-4M13 5h6v6M19 5l-8 8", search: "M17 11a6 6 0 11-12 0 6 6 0 0112 0zM15.5 15.5L20 20", cross: "M7 7l10 10M17 7L7 17",
  right: "M9 6l6 6-6 6", left: "M15 6l-6 6 6 6", copy: "M9 8.5h9a1 1 0 011 1V19a1 1 0 01-1 1H9a1 1 0 01-1-1V9.5a1 1 0 011-1zM5.5 15.5A1.5 1.5 0 014 14V5.5A1.5 1.5 0 015.5 4H13",
  today: "M15.5 12a3.5 3.5 0 11-7 0 3.5 3.5 0 017 0zM12 3.5v2M12 18.5v2M3.5 12h2M18.5 12h2M6 6l1.4 1.4M16.6 16.6L18 18M18 6l-1.4 1.4M7.4 16.6L6 18",
  work: "M4 7h10M4 12h16M4 17h7M19.8 7a1.8 1.8 0 11-3.6 0 1.8 1.8 0 013.6 0zM16.8 17a1.8 1.8 0 11-3.6 0 1.8 1.8 0 013.6 0z",
  sources: "M19 6.5C19 7.9 15.9 9 12 9S5 7.9 5 6.5 8.1 4 12 4s7 1.1 7 2.5zM5 6.5v11c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-11M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5",
  list: "M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.5M4.5 12h.5M4.5 17.5h.5", alert: "M12 4.5L20.5 19h-17zM12 10v4M12 16.5v.3",
  turn: "M19 12a7 7 0 01-12.5 4.3M5 12A7 7 0 0117.5 7.7M17.5 4v4h-4M6.5 20v-4h4", pen: "M5 19l1-4L16 5l3 3L9 18zM14 7l3 3",
  lock: "M7 11h10a1 1 0 011 1v7a1 1 0 01-1 1H7a1 1 0 01-1-1v-7a1 1 0 011-1zM8.5 11V8a3.5 3.5 0 017 0v3",
  page: "M7 4h7l4 4v12H7zM14 4v4h4M10 12h5M10 16h5"
};
const icon = (name, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${LINES[name]}"/></svg>`;

// Front views: the depth, then the rows from the top, where a number repeats the letter after it, and 3* the row.
// l color, m darker, d darkest, h highlight, w white, n black
const FRONT = {
  calendar: "2 .ll5.ll. 3*11l l9wl lwdwdwdwdwl l9wl lwdwllwdwwl l3wll4wl lwdwdwd3wl 11l",
  tooth: "2 .3l3.3l. l3wl.l3wl l4wl4wl 2*l9wl .l7wl. .l3wl3wl. .lwwl.lwwl. .lwl3.lwl. ..l5.l..",
  lock: "4 3.5l3. ..3l.3l.. 3*..ll3.ll.. 2*11l 2*4l3n4l 5ln5l 2*11l",
  coin: "2 3.5l3. ..l5dl.. .ldd3hddl. l3dh5dl l3d3h3dl l5dh3dl .ldd3hddl. ..l5dl.. 3.5l3.",
  heart: "3 ..3l.3l.. .lh7l. lh9l 11l .9l. ..7l.. 3.5l3. 4.3l4. 5.l5.",
  house: "6 5.l5. 4.3l4. 3.5l3. ..7l.. .9l. 11l .9m. 2*.mhhmm3dm. 2*.5m3dm.",
  book: "2 ll7.ll lwll3.llwl l3wl.l3wl lwddwlwddwl l4wl4wl lwddwlwddwl l4wl4wl 3lwwlww3l ..7l.. 4.3l4.",
  people: "3 2*..hh3.hh.. 4*.4l.4m. 3*..ll3.mm..",
  microphone: "3 3.5l3. 3.lhlhl3. 3.5l3. 3.lhlhl3. 3.5l3. .m.5l.m. .m..3l..m. .mm5.mm. ..7m.. 5.m5. 3.5m3.",
  folder: "3 4.3l4. 3.l3.l3. 2*11l 4l3h4l 4d3h4d 3*11m",
  letter: "2 11l ld7wdl lwd5wdwl lwwd3wdwwl l3wdwd3wl l4wd4wl 2*l9wl 11l",
  server: "5 .9l. .l5dhdl. .9l. .l5dhdl. .9l. .l5dhdl. .9l. .l3dhdhdl. .9l. .9m.",
  camera: "4 .3m7. 11l lhh5lhhl 4l3w4l 3*3lw3dw3l 4l3w4l 11l",
  sheet: "2 .7l3. .l5wll.. .lwdd3wll. .l7wl. .lw5dwl. .l7wl. .lw5dwl. .l7wl. .lwddwwhhl. .l5whhl. .9l.",
  hammer: "3 .9l. 2*10lh .3l3mll.. 7*4.3w4.",
  flame: "3 5.l5. 5.ll4. ..l.3l4. ..5l.l.. .8l.. .3lhh3l.. 4l3h4l 3lhhwhh3l llhh3whhll .lh5whl. ..h5wh..",
  plant: "3 .3l3.3l. 5l.5l lh3l.3lhl .llhl.lhll. 3.lhlhl3. 2*5.h5. .9w. 2*..7d.. 3.5d3."
};
// Words that pick a shape, without accents. With no match the shape is abstract, and claims no subject
const WORDS = {
  key: "key password chave senha llave clave contrasena",
  lock: "lock security privacy cadeado trava seguranca privacidade candado cerradura cerrojo seguridad privacidad",
  tooth: "tooth dentist dental dentista dente diente",
  heart: "doctor clinic hospital health medicine vaccine blood medico clinica saude remedio farmacia vacina exame sangue salud medicina vacuna",
  car: "car van truck vehicle tire carro furgao caminhao veiculo pneu coche furgoneta camion vehiculo",
  hammer: "repair plumber noise leak conserto encanador barulho vazamento obra reparacion fontanero ruido fuga",
  house: "house apartment lease rent casa apartamento aluguel imovel condominio alquiler piso vivienda",
  flame: "kiln oven fire gas heating forno fogo horno fuego calefaccion",
  plant: "garden plant seed greenhouse jardim horta planta muda estufa jardin huerto invernadero",
  box: "delivery package parcel order part entrega pacote encomenda pedido peca caixa paquete pieza envio caja",
  server: "server cloud database backup servidor nuvem nube respaldo",
  camera: "photo camera video picture foto filme imagem pelicula imagen",
  microphone: "podcast music choir concert talk interview musica coro concerto palestra entrevista concierto charla",
  hat: "course school class exam curso escola aula escuela clase universidad universidade",
  book: "reading library guide livro leitura guia libro lectura",
  letter: "letter email mail invitation carta convite correo invitacion",
  people: "team family group volunteer equipe familia grupo voluntario equipo",
  coin: "tax invoice payment bank budget money imposto fatura pagamento orcamento dinheiro banco impuesto factura pago presupuesto dinero",
  sheet: "form document contract permit report insurance formulario documento contrato relatorio seguro permiso informe",
  folder: "file archive folder shelves arquivo pasta prateleira archivo carpeta estanteria",
  calendar: "date schedule calendar appointment agenda data horario calendario fecha cita"
};
const ABSTRACT = ["cube", "steps", "gem"];
const hash = text => [...String(text)].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0, 2166136261);
const rules = Object.entries(WORDS).map(([shape, words]) => [shape, new RegExp(`(?<![a-z0-9])(?:${words.replace(/ /g, "|")})(?:s|es)?(?![a-z0-9])`)]);
const subject = (title, more, seed) => [fold(title), fold(more)].map(text => rules.find(([, rule]) => rule.test(text))?.[0]).find(Boolean) || ABSTRACT[hash(seed) % ABSTRACT.length];

const mix = (a, b, t) => "#" + [1, 3, 5].map(i => { const v = parseInt(a.slice(i, i + 2), 16); return round(v + (parseInt(b.slice(i, i + 2), 16) - v) * t).toString(16).padStart(2, "0"); }).join("");
const { abs, ceil, cos, floor, hypot, max, min, round, sin, PI } = Math;

function cells(name, leaves) {
  const map = new Map(), put = (x, y, z, k) => map.set(`${x},${y},${z}`, [x, y, z, k]);
  const box = (x0, x1, y0, y1, z0, z1, k) => { for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) for (let z = z0; z <= z1; z++) { const v = k.call ? k(x, y, z) : k; if (v) put(x, y, z, v); } };
  const coded = {
    car() {
      box(-7, 6, -3, 2, 1, 3, "l"); box(-5, 3, -2, 1, 4, 5, (x, y) => x === -1 && (y === 1 || y === -2) ? "l" : "v"); box(-4, 2, -2, 1, 6, 6, "l");
      for (const x of [-5, -4, 3, 4]) for (const y of [-3, 2]) box(x, x, y, y, 0, 1, "n");
      box(6, 6, -3, 2, 2, 2, (x, y) => y === -1 || y === 0 ? "n" : "h");
    },
    key: () => box(-7, 7, 0, 1, 0, 14, (x, y, z) => {
      const u = (x - z + 7) / 1.414, v = (x + z - 7) / 1.414, r = hypot(u + 4.2, v);
      return (r <= 3.7 && r > 1.5 || u > -1 && u <= 8 && abs(v) <= .9 || (abs(u - 4.3) < .8 || abs(u - 7.2) < .8) && v < 0 && v > -3.6) && "l";
    }),
    hat() { box(-2, 2, -2, 2, 2, 5, "m"); box(-5, 5, -5, 5, 6, 6, "l"); box(5, 5, 1, 1, 1, 6, "h"); },
    box: () => box(-4, 4, -4, 4, 0, 6, (x, y, z) => !y || !x && z < 6 ? "h" : z === 6 ? "l" : "m"),
    cube: () => box(-3, 3, -3, 3, 0, 6, (x, y, z) => (abs(x) === 3) + (abs(y) === 3) + (z === 0 || z === 6) > 1 ? "h" : "m"),
    steps: () => box(-5, 4, -2, 2, 0, 9, (x, y, z) => { const top = 1 + 2 * floor((x + 5) / 2); return z <= top && (z === top ? "l" : "m"); }),
    gem: () => box(-5, 5, -5, 5, 0, 10, (x, y, z) => { const d = abs(x) + abs(y) + abs(z - 5); return d <= 5 && (z <= 5 ? "m" : d === 5 && (!x || !y) ? "h" : "l"); }),
    tree() {
      const grow = (x, y, z, k) => put(round(x), round(y), round(z), k), tips = [];
      box(0, 0, 0, 0, 0, 19, "l"); box(1, 1, 0, 0, 0, 4, "l"); box(0, 0, 1, 1, 0, 4, "l");
      for (let g = 0; g < 11; g++) {
        const side = g % 2 ? 1 : -1, el = (12 + g * 7) * PI / 180, long = 14.5 - g * .45, f = ((g * 5) % 3 - 1) * .22, at = t => [side * t * cos(el), 7 + g * 1.15 + t * sin(el) + t * t * .03];
        for (let t = 0; t <= long; t += .5) { const [u, z] = at(t); grow(u * .71 + t * f, -u * .71 + t * f, z, "m"); }
        for (let j = 0; j < 6; j++) { const t = long * (1 - j * .14) + .8, [u, z] = at(t), o = j ? (j % 2 ? 2.2 : -2.2) : 0, w = side * o * sin(el) * .7; tips.push([j * 20 + g, u * .71 + t * f - w, -u * .71 + t * f + w, z + o * cos(el)]); }
      }
      tips.sort((a, b) => a[0] - b[0]).slice(0, leaves.length).forEach(([, x, y, z], i) => grow(x, y, z, leaves[i]));
    }
  };
  if (coded[name]) coded[name](); else {
    const [depth, ...rows] = FRONT[name].replace(/(\d)\*(\S+) ?/g, (_, n, row) => `${row} `.repeat(n)).trim().split(" ").map((row, i) => i ? row.replace(/(\d+)(\D)/g, (_, n, k) => k.repeat(n)) : +row);
    rows.forEach((row, i) => [...row].forEach((k, x) => { if (k !== ".") for (let y = 0; y < depth; y++) put(x - 5, (depth >> 1) - y, rows.length - 1 - i, "hwd".includes(k) && y && y < depth - 1 ? "m" : k); }));
  }
  return map;
}

const CPU = { willReadFrequently: true }; // a canvas of the graphics card may come out empty while the browser starts
const shape = (g, points, fill, line, width) => { g.beginPath(); points.forEach(([a, b], i) => i ? g.lineTo(a, b) : g.moveTo(a, b)); g.closePath(); g.fillStyle = fill; g.fill(); if (line) { g.strokeStyle = line; g.lineWidth = width; g.stroke(); } };
// The top, the left and the right of one block, whose top is centred at x, y
const faces = (x, y, a, b, h) => { const l = [x - a, y], m = [x, y + b], r = [x + a, y], down = ([x, y]) => [x, y + h]; return [[[x, y - b], r, m, l], [l, m, down(m), down(l)], [m, r, down(r), down(m)]]; };
const inks = (color, light) => light
  ? { l: color, m: mix(color, "#1d3650", .3), d: mix(color, "#12263a", .62), h: mix(color, "#ffffff", .7), w: "#f6fafd", n: "#22303e", v: "#8fb6d6", g: "#25a566", p: "#c6d4e2" }
  : { l: color, m: mix(color, "#0a1a2b", .42), d: mix(color, "#07131f", .78), h: mix(color, "#ffffff", .72), w: "#d5e6f5", n: "#0b1522", v: "#7fa9c9", g: "#5fe3a1", p: "#13263a" };
/* The blocks, from the back to the front. The one at 0,0,0 is at x, y of the canvas */
function blocks(map, s, shades, light) {
  const voxels = [...map.values()].sort((a, b) => a[0] + a[1] + a[2] - b[0] - b[1] - b[2]), X = ([x, y]) => (x - y) * s, Y = ([x, y, z]) => (x + y) * s / 2 - z * s;
  const xs = voxels.map(X), ys = voxels.map(Y), x0 = min(...xs) - s * 2.6, y0 = min(...ys) - s * 2.1, width = max(...xs) + s * 2.6 - x0, height = max(...ys) + s * 3.1 - y0;
  const scale = min(3, max(2, ceil(devicePixelRatio || 1))), canvas = document.createElement("canvas"), g = canvas.getContext("2d", CPU);
  canvas.width = ceil(width * scale); canvas.height = ceil(height * scale); g.scale(scale, scale); g.translate(-x0, -y0);
  const has = (x, y, z) => map.has(`${x},${y},${z}`), face = (points, fill) => shape(g, points, fill, light ? "#102a4433" : "#030a1257", s * .07);
  for (const v of voxels) {
    const [x, y, z, k] = v, [top, left, right] = faces(X(v), Y(v), s, s / 2, s), q = shades[k] || k;
    if (!has(x, y, z + 1)) face(top, mix(q, "#ffffff", k === "p" ? (light ? .25 : .03) : light ? .3 : .22));
    if (!has(x, y + 1, z)) face(left, q);
    if (!has(x + 1, y, z)) face(right, light ? mix(q, "#1b3147", .24) : mix(q, "#040b14", .45));
  }
  return { canvas, g, x: -x0, y: -y0, width, height };
}
const cache = new Map();
/* options: light, base (a disc under it), radius, ticks (a mark per check), leaves (a color per leaf) */
function draw(name, color, s, options = {}) {
  const id = JSON.stringify([name, color, s, options]), { light, base, ticks = 0, leaves = [], radius = 7 } = options;
  if (cache.has(id)) return cache.get(id);
  const map = cells(name, leaves), set = (x, y, k) => map.set(`${x},${y},-1`, [x, y, -1, k]), marks = min(ticks, 6);
  if (base) for (let x = -radius; x <= radius; x++) for (let y = -radius; y <= radius; y++) if (hypot(x, y) <= radius + .4) set(x, y, "p");
  for (let k = 0; k < marks; k++) for (let q = -2; q <= 2; q++) { const a = PI / 4 + (k - (marks - 1) / 2) * .52 + q * .085; set(round(cos(a) * radius), round(sin(a) * radius), "g"); }
  const { canvas, width, height } = blocks(map, s, inks(color, light), light);
  const figure = { src: canvas.toDataURL(), width: round(width), height: round(height) };
  cache.set(id, figure); return figure;
}

/* The ground, for this page and for work.js: its colors, one tile of it and one stone of a road */
const A = 13, B = 6.5, looks = light => light
  ? { base: "#d3dfea", left: ["#8ea6bd", .32], right: ["#7d97b0", .5], top: ["#ffffff", .3], line: "#5c7a9647", dot: "#9ab0c6", island: .55, rim: .8, plain: .24, loose: .5 }
  : { base: "#0d1d2e", left: ["#050a12", .3], right: ["#050a12", .55], top: ["#8fb8dc", .05], line: "#0309118c", dot: "#33506b", island: .15, rim: .34, plain: .1, loose: .75 };
const noise = (a, b) => { const v = sin(a * 127.1 + b * 311.7) * 43758.5453; return v - floor(v); }, far = (x, y, s) => hypot(x - s.x, (y - s.y) * 2);
const apart = (x, y, [a, b], [c, d]) => { const dx = c - a, dy = d - b, t = max(0, min(1, ((x - a) * dx + (y - b) * dy) / (dx * dx + dy * dy || 1))); return hypot(x - a - dx * t, (y - b - dy * t) * 1.7); };
function sheet(canvas, width, height) {
  const g = canvas.getContext("2d", CPU); canvas.width = width * 2; canvas.height = height * 2; canvas.style.width = `${width}px`; canvas.style.height = `${height}px`; g.scale(2, 2);
  return g;
}
function slab(g, X, Z, q, look, r) {
  const [top, left, right] = faces(X, Z, A, B, 8), face = (points, shade, t) => shape(g, points, mix(q, shade, t), look.line, .6);
  face(left, ...look.left); face(right, ...look.right); face(top, look.top[0], look.top[1] + r * .05);
}
function stone(g, x, y, fill, glow) {
  g.shadowColor = glow || "transparent"; g.shadowBlur = glow ? 14 : 0;
  shape(g, [[x, y - 2.4], [x + 4.6, y], [x, y + 2.4], [x - 4.6, y]], fill);
}
/* A road of blocks, with an island per item, lit from the current one to the stage */
function ground(canvas, { width, height, stops, stage, wide, light }) {
  const g = sheet(canvas, width, height), look = looks(light);
  const road = stops.map(s => [s.x, s.y]).reverse(), first = stops[0];
  if (stage && first) road.push(...wide ? [[first.x, first.y - 52], [first.x + 34, first.y - 69], [stage.x - stage.r * 1.12, first.y - 69], [stage.x - stage.r * .45, stage.y - stage.r * .28]] : [[stage.x - stage.r * .7, stage.y - stage.r * .1]]);
  const away = (x, y) => min(...road.slice(1).map((to, k) => apart(x, y, road[k], to)));
  for (let j = 0; j * B < height + 20; j++) for (let i = 0; i * 2 * A < width + 20; i++) {
    const X = i * 2 * A + (j % 2 ? A : 0), Y = j * B, r = noise(i, j), onStage = stage ? far(X, Y, stage) / stage.r : 9, stop = stops.reduce((m, s) => !m || far(X, Y, s) < far(X, Y, m) ? s : m, null), near = stop ? far(X, Y, stop) / 40 : 9, onRoad = away(X, Y) / 17;
    let lift = 0, color = look.base, tint = 0; g.globalAlpha = 1;
    if (onStage < 1) { const rim = onStage > .9; lift = rim ? 4 : 0; color = stage.color; tint = rim ? look.rim : look.plain * (2 - onStage); }
    else if (near < 1) { lift = 2; color = stop.color; tint = stop.on ? look.rim : look.island; }
    else if (onRoad >= 1) { const d = min((onStage - 1) * 1.5, (onRoad - 1) * .55, (near - 1) * .7); if (d >= 1 || r < d * 1.05) continue; lift = -4 - r * 9; g.globalAlpha = (1 - d) * look.loose; }
    slab(g, X, Y - lift, mix(look.base, color, tint), look, r);
  }
  g.globalAlpha = 1; const current = stops.find(s => s.on); let lit = false, offset = 0;
  for (let k = 1; k < road.length; k++) {
    const [a, b] = road[k - 1], [c, d] = road[k], long = hypot(c - a, d - b); lit = lit || current && a === current.x && b === current.y;
    for (; offset < long; offset += 12) {
      const x = a + (c - a) * offset / long, y = b + (d - b) * offset / long; if (stage && far(x, y, stage) < stage.r * .8 || stops.some(s => far(x, y, s) < 30)) continue;
      stone(g, x, y, lit ? mix(current.color, light ? "#10202f" : "#ffffff", .25) : look.dot, lit && !light && current.color);
    }
    offset -= long;
  }
}
