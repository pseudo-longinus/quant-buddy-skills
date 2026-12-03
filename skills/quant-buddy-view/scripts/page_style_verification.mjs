import { readFileSync } from 'node:fs';

// Font sizes come from the approved style assets, independent of page-authored CSS.
// Other design checks keep the same rules for every preset.
export function dashboardDesignOptions(required) {
  const presets = [['financial_terminal', 'v2'], ['research_report', 'v1']];
  const styleSheets = presets.map(([style, revision]) => {
    const asset = new URL(`../assets/page-style-${revision}/${style}.css`, import.meta.url);
    const css = readFileSync(asset, 'utf8').replace(/\r\n/g, '\n').trimEnd();
    return { style, revision, text: `\n${css}\n` };
  });
  return { required, styleSheets };
}
