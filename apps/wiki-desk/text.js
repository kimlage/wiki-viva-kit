/* Words, links, Markdown, days and hours. Whatever comes from the data is escaped here. */
"use strict";
const LANGUAGES = ["en", "es", "pt"], LOCALES = ["en-US", "es-ES", "pt-BR"];
let lang = "en", locale = "en-US", zone = 0, today = "";

function speak(code) {
  const at = Math.max(0, LANGUAGES.indexOf(String(code || "").slice(0, 2).toLowerCase()));
  lang = LANGUAGES[at]; locale = document.documentElement.lang = LOCALES[at];
}
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const t = (key, values = {}) => (DESK_STRINGS[key]?.[LANGUAGES.indexOf(lang)] ?? key).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
const h = (key, values) => esc(t(key, values)), many = (key, n) => t(`${key}_${n === 1 ? "one" : "other"}`, { n });
const cap = s => s.charAt(0).toUpperCase() + s.slice(1), low = s => /^(?!To|Yes)\w+day\b/.test(s) ? s : s.charAt(0).toLowerCase() + s.slice(1);
const join = list => list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} ${t("and")} ${list.at(-1)}`;
const fold = text => String(text ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const decode = text => { try { return decodeURIComponent(text); } catch { return text; } };

/* Links: only safe addresses become one, and a full path of this computer counts as a file */
function address(url) {
  url = String(url ?? "").replace(/[\u0000-\u001f\u007f]/g, "").trim();
  if (/^\/[^/]/.test(url)) url = `file://${encodeURI(url).replace(/[?#]/g, encodeURIComponent)}`;
  return /^[a-z][a-z0-9+.-]+:/i.test(url) && !/^(?:javascript|data|vbscript|blob|filesystem|view-source|about):/i.test(url)
    ? url.replace(/\s/g, "%20") : "";
}
function anchor(url, html, attrs = "") {
  const to = address(url);
  if (!to) return html;
  // A page that came over http cannot open a file, so there the link copies the path
  if (/^file:/i.test(to) && location.protocol !== "file:") return `<a href="${esc(to)}" data-do="path:${esc(to)}" ${attrs}>${html}<span class="sr"> (${h("copiesPath")})</span></a>`;
  return /^(?:https?|file):/i.test(to)
    ? `<a href="${esc(to)}" target="_blank" rel="noopener noreferrer" ${attrs}>${html}<span class="sr"> (${h("newTab")})</span></a>`
    : `<a href="${esc(to)}" ${attrs}>${html}</a>`;
}

/* Markdown: paragraphs, nested lists, links, bold, emphasis and code, which is what the items use */
const INLINE = new RegExp([
  /`([^`]+)`/, /!?\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(\s*(?:<([^<>]*)>|((?:[^\s()<>]|\([^\s()]*\))+))(?:\s+"[^"]*")?\s*\)/,
  /\[\[(?:[^\[\]|]*\|)?([^\[\]|]+)\]\]/, /\*\*([^*]+(?:\*[^*]+)*?)\*\*/, /\*([^*\s][^*]*)\*/, /(?<!\w)_([^_\s][^_]*)_(?!\w)/,
  /(<br\s*\/?>)/, /\\([\\`*_[\]()#+.!|<>-])/, /(https?:\/\/[^\s<>"')\]]*[^\s<>"')\].,;:!?])/
].map(rule => rule.source).join("|"), "g");
function inline(text, links = true) {
  const s = String(text ?? "");
  let out = "", at = 0;
  for (const found of s.matchAll(INLINE)) {
    const [all, code, name, held, to, wiki, bold, star, under, br, mark, bare] = found, url = held || to || bare;
    out += esc(s.slice(at, found.index)); at = found.index + all.length;
    if (code) out += `<code>${esc(code)}</code>`;
    else if (url) { const shown = bare ? esc(bare) : inline(name || url, false); out += links ? anchor(url, shown) : shown; }
    else if (bold) out += `<b>${inline(bold, links)}</b>`;
    else if (star || under) out += `<em>${inline(star || under, links)}</em>`;
    else out += br ? "<br>" : esc(wiki || mark || name);
  }
  return out + esc(s.slice(at));
}
function plain(text) {
  const box = document.createElement("template"); box.innerHTML = inline(text, false);
  return box.content.textContent.replace(/\s+/g, " ").trim();
}
function markdown(text) {
  const lines = String(text ?? "").replace(/^\s*#{1,6}\s+(.+)$/gm, "\n**$1**\n").split(/\r?\n/), ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/, out = [];
  for (let i = 0, m; i < lines.length;) {
    if (!lines[i].trim()) i++;
    else if ((m = ITEM.exec(lines[i]))) {
      const deep = m[1].length, tag = /\d/.test(m[2]) ? "ol" : "ul", items = [];
      for (let n; i < lines.length; i++) {
        const at = lines[i].search(/\S/), last = items.at(-1);
        if ((n = ITEM.exec(lines[i])) && at <= deep + 1) items.push([n[3]]);
        else if (at < 1) break;
        else if (n || last[1]) last.push(lines[i].slice(Math.min(deep + 2, at)));
        else last[0] += ` ${lines[i].trim()}`;
      }
      out.push(`<${tag}>${items.map(([first, ...rest]) => `<li>${inline(first)}${markdown(rest.join("\n"))}</li>`).join("")}</${tag}>`);
    } else {
      const part = [];
      while (lines[i]?.trim() && !(part.length && ITEM.test(lines[i]))) part.push(lines[i++].trim());
      out.push(`<p>${inline(part.join(" "))}</p>`);
    }
  }
  return out.join("");
}

/* Days and hours, in the time zone of the reading: a late evening is not tomorrow yet */
const local = ms => new Date(ms + zone * 6e4).toISOString().slice(0, 16), now = () => local(Date.now());
function clock(reading) {
  const m = /([+-])(\d\d):(\d\d)$/.exec(reading || "");
  zone = m ? (m[1] + 1) * (m[2] * 60 + +m[3]) : -new Date().getTimezoneOffset();
  today = now().slice(0, 10);
}
function wall(value) {
  const iso = String(value || ""), ms = /T.*(?:Z|[+-]\d\d:\d\d)$/.test(iso) && Date.parse(iso);
  return ms ? local(ms) : iso.slice(0, 16);
}
const day = iso => new Date(`${iso.slice(0, 10)}T12:00:00Z`), shift = (iso, n) => new Date(+day(iso) + n * 864e5).toISOString().slice(0, 10);
const gap = iso => Math.round((day(iso) - day(today)) / 864e5);
// Takes an hour, or a date with one
function hour(time) {
  const m = /(\d\d?):(\d\d)/.exec(time || "");
  return !m ? "" : lang === "pt" ? `${+m[1]}h${m[2] === "00" ? "" : m[2]}` : `${lang === "en" ? m[1] : +m[1]}:${m[2]}`;
}
const named = (iso, options) => new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }).format(day(iso));
const year = (iso, before) => Math.abs(gap(iso)) > 180 ? before + iso.slice(0, 4) : "";
const brief = iso => lang === "en" ? named(iso, { month: "short", day: "numeric" }) + year(iso, ", ") : `${iso.slice(8, 10)}/${iso.slice(5, 7)}${year(iso, "/")}`;
const long = iso => lang === "en" ? named(iso, { weekday: "long", month: "long", day: "numeric" }) + year(iso, ", ") : `${named(iso, { weekday: "long" })}, ${brief(iso)}`;
const near = iso => { const k = { "-1": "yesterday", 0: "today", 1: "tomorrow" }[gap(iso)]; return k ? low(t(k)) : long(iso); };
const exact = iso => `${named(iso, { weekday: "long" })}, ${lang === "en" ? iso : iso.split("-").reverse().join("/")}`;
const heading = iso => cap(named(iso, { weekday: "long", month: "long", day: "numeric" }));
