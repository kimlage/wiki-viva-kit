// Texts with less contrast than WCAG AA asks, against the backgrounds painted behind them.
export function faintText(): string[] {
  const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
  const rgba = (color: string) => {
    canvas.clearRect(0, 0, 1, 1); canvas.fillStyle = color; canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data; return [r, g, b, a / 255];
  };
  const over = (top: number[], under: number[]) => [0, 1, 2].map((n) => top[n] * top[3] + under[n] * (1 - top[3]));
  const light = (color: number[]) => color.slice(0, 3).map((n) => n / 255).map((n) => n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4)
    .reduce((sum, n, at) => sum + n * [0.2126, 0.7152, 0.0722][at], 0);
  const root = getComputedStyle(document.documentElement);
  const pages = ["--bg", "--glow"].map((name) => rgba(root.getPropertyValue(name)));
  const faint: string[] = [];
  const check = (element: Element, text: string, style: CSSStyleDeclaration) => {
    const layers: number[][] = [];
    for (let at: Element | null = element; at && at !== document.body; at = at.parentElement) layers.unshift(rgba(getComputedStyle(at).backgroundColor));
    const size = parseFloat(getComputedStyle(element).fontSize), large = size >= 24 || size >= 18.66 && Number(getComputedStyle(element).fontWeight) >= 700;
    for (const page of pages) {
      const under = layers.reduce((color, layer) => over(layer, color), page.slice(0, 3)), ink = over(rgba(style.color), under);
      const [a, b] = [light(ink), light(under)].sort((x, y) => y - x), ratio = (a + 0.05) / (b + 0.05);
      if (ratio < (large ? 3 : 4.5)) faint.push(`${text.trim().slice(0, 40)}: ${ratio.toFixed(2)}`);
    }
  };
  for (const element of document.querySelectorAll("body *")) {
    if (!element.checkVisibility({ visibilityProperty: true, opacityProperty: true }) || element.closest(".sr, .skip, [disabled]")) continue;
    const text = [...element.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent).join("");
    if (text.trim()) check(element, text, getComputedStyle(element));
    if (element instanceof HTMLInputElement && element.placeholder) check(element, element.placeholder, getComputedStyle(element, "::placeholder"));
  }
  return [...new Set(faint)];
}
