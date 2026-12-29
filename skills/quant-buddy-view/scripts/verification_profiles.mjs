const ALL_VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 1000, mobile: false },
  { name: 'mobile390', width: 390, height: 844, mobile: true },
  { name: 'mobile320', width: 320, height: 720, mobile: true },
  { name: 'mobile390Short', width: 390, height: 600, mobile: true },
  { name: 'mobile320Short', width: 320, height: 600, mobile: true },
];

// 控制台核心错误判定：queryDataGrant/queryFormulaPackage 等 CORS、mixed-content、Failed to fetch、
// 运行时异常都算阻塞性核心错误；但平台注入的 /webapi/skill/track 分析埋点是 fire-and-forget，
// 本地 file://(origin=null) 与跨子域验收都会因后端未回 CORS 头失败，不是数据接口，降为非核心告警。
export const CORE_ERROR_RE = /queryFormulaPackage|CORS|mixed-content|Failed to fetch|ReferenceError|TypeError/i;
export const TRACKER_NOISE_RE = /\/webapi\/skill\/track\b|\/skill\/track\b/;

export function isCoreConsoleError(text) {
  const s = String(text || '');
  return CORE_ERROR_RE.test(s) && !TRACKER_NOISE_RE.test(s);
}

const PROFILES = {
  full: {
    viewports: ALL_VIEWPORTS,
    checkLayout: true,
    cardRuntimeOnly: false,
  },
  'fork-local': {
    viewports: [ALL_VIEWPORTS[0], ALL_VIEWPORTS[2]],
    checkLayout: true,
    cardRuntimeOnly: false,
  },
  'self-built': {
    viewports: ALL_VIEWPORTS,
    checkLayout: true,
    requireDashboardDesign: true,
    cardRuntimeOnly: false,
  },
  'public-smoke': {
    // P0（2026-12-29）口径拉齐：desktop 视口与本地 self-built/fork-local 的 desktop
    // （1440x1000）完全一致，保证"本地验收通过 ⇒ 公网冒烟同一判定"；此前 1280x800
    // 更矮的视口曾让同一 hybrid-v1 页面在本地通过、publicSmoke 独报首屏证据缺失。
    viewports: [{ name: 'publicSmoke', width: 1440, height: 1000, mobile: false },
      { name: 'mobile390', width: 390, height: 844, mobile: true }],
    checkLayout: false,
    // 发布冒烟不跑完整布局/设计检查，但移动视口横向溢出是验收红线（AGENTS.md §7），
    // 这里只断言 scrollWidth <= clientWidth，保持秒级耗时。
    checkMobileOverflow: true,
    checkShareShellHeader: true,
    cardRuntimeOnly: false,
    // 注意：public-smoke 只验证公网功能结构（运行态、核心错误、CORS）+ 移动横向溢出单项，
    // 不跑布局/设计检查。它通过 ≠ 视觉质量通过；视觉结论必须来自 full / self-built / ui-refinement 的三视口设计检查 + 截图审阅。
  },
  'ui-refinement': {
    viewports: ALL_VIEWPORTS,
    checkLayout: true,
    checkShareModal: true,
    cardRuntimeOnly: false,
  },
  'live-only': {
    viewports: [],
    checkLayout: false,
    cardRuntimeOnly: true,
  },
};

export function resolveVerificationProfile(name = 'full') {
  const normalized = String(name || 'full').trim().toLowerCase();
  const profile = PROFILES[normalized];
  if (!profile) {
    const error = new Error(`unknown verification profile: ${name}`);
    error.code = 'UNKNOWN_VERIFICATION_PROFILE';
    throw error;
  }
  return {
    name: normalized,
    viewports: profile.viewports.map(viewport => ({ ...viewport })),
    checkLayout: profile.checkLayout,
    checkMobileOverflow: profile.checkMobileOverflow === true,
    requireDashboardDesign: profile.requireDashboardDesign === true,
    checkShareModal: profile.checkShareModal === true,
    checkShareShellHeader: profile.checkShareShellHeader === true,
    cardRuntimeOnly: profile.cardRuntimeOnly,
  };
}

export function parseExtraViewport(value, index = 1) {
  const text = String(value || '').trim();
  const match = text.match(/^(?:([a-zA-Z][a-zA-Z0-9_-]{0,31}):)?(\d{2,4})x(\d{2,4})$/i);
  if (!match) {
    const error = new Error(`invalid extra viewport: ${text || '(empty)'}; expected [name:]WIDTHxHEIGHT`);
    error.code = 'INVALID_EXTRA_VIEWPORT';
    throw error;
  }
  const width = Number(match[2]);
  const height = Number(match[3]);
  if (width < 240 || width > 3840 || height < 200 || height > 2160) {
    const error = new Error(`extra viewport out of range: ${width}x${height}`);
    error.code = 'INVALID_EXTRA_VIEWPORT';
    throw error;
  }
  return {
    name: match[1] || `extra${index}_${width}x${height}`,
    width,
    height,
    mobile: width <= 680,
  };
}

// R4-M1 (V2)：本地多视口单页热切换规划（QBV_R4_FAST_VIEWPORT，默认 1）。
// 纯函数：输入视口列表，输出每个视口的加载方式。
// - 首个视口（桌面）始终冷加载；
// - 后续视口默认热切换（同一 page setViewportSize + resize 事件）；
// - 第一个 ≤340px 窄屏视口保留一次独立冷加载（防漏检移动端首屏媒体查询
//   初始态或 ECharts 初始 0 宽问题）；
// - 公网 URL / 开关关闭 / 单视口 → 全部冷加载（行为与历史完全一致）。
export function planViewportLoads(viewports, { isLocal = false, enabled = true } = {}) {
  const list = Array.isArray(viewports) ? viewports : [];
  if (!enabled || !isLocal || list.length <= 1) {
    return list.map(viewport => ({ name: viewport.name, mode: 'cold' }));
  }
  let sawColdNarrow = false;
  return list.map((viewport, index) => {
    if (index === 0) return { name: viewport.name, mode: 'cold' };
    if (Number(viewport.width) <= 340 && !sawColdNarrow) {
      sawColdNarrow = true;
      return { name: viewport.name, mode: 'cold' };
    }
    return { name: viewport.name, mode: 'hot' };
  });
}
