#!/usr/bin/env node
/*
 * Verify a generated QuantBuddy page before upload/update.
 *
 * Usage:
 *   node scripts/verify_page.mjs output/pages/demo.html
 *   node scripts/verify_page.mjs https://pages.quantbuddy.cn/...
 *   node scripts/verify_page.mjs output/pages/demo.html --manifest output/pages/demo.manifest.json
 *   node scripts/verify_page.mjs output/pages/demo.html --require-browser
 *   node scripts/verify_page.mjs https://pages.quantbuddy.cn/... --require-live-data
 *   node scripts/verify_page.mjs output/pages/demo.html --card-runtime-only
 *   node scripts/verify_page.mjs output/pages/demo.html --card-runtime-structure-only
 */

import fs from 'node:fs';
import { inspectChartPresentation, chartPresentationProblems } from './chart_presentation.mjs';
import crypto from 'node:crypto';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { findBrowser, playwrightLaunchAttempts, playwrightSearchRoots } from './browser_dependencies.mjs';
import { parseExtraViewport, resolveVerificationProfile, planViewportLoads, CORE_ERROR_RE, TRACKER_NOISE_RE, isCoreConsoleError } from './verification_profiles.mjs';
import { publicPreviewContextProblems, shareShellHeaderProblems } from './public_preview_context.mjs';
import { staticImageProblems } from './image_verification.mjs';
import { cardVisualContractProblems } from './card_visual_contract.mjs';
import { dashboardDesignMetrics, dashboardDesignGate, DESIGN_FIX_HINTS } from './dashboard_design_checks.mjs';
import { dashboardDesignOptions } from './page_style_verification.mjs';
import { pageTitleMetrics, pageTitleProblems } from './page_title_checks.mjs';
import { liveAction, liveResponse, liveRequestProblems, bindingPolicy, requestBinding, bindingProblems, truncatedFullColumn } from './live_request_verification.mjs';
import { assetInfoSelectionMetrics } from './asset_info_selection_checks.mjs';
// Optional diagnostics must not turn an old successful page into a failure.
const labelChecks = await import('./data_label_checks.mjs').catch(() => ({
  readDataLabels: async () => ({checked:false, advisory:true, warnings:['LABEL_CHECK_UNAVAILABLE']}),
  summarizeDataLabels: () => ({checked:false, advisory:true, warnings:['LABEL_CHECK_UNAVAILABLE']}),
}));

const args = process.argv.slice(2);
const expectedTitleIdx = args.indexOf('--expected-title');
const expectedTitle = expectedTitleIdx >= 0 ? String(args[expectedTitleIdx + 1] || '').replace(/\s+/g, ' ').trim() : null;
if (expectedTitleIdx >= 0 && (!expectedTitle || expectedTitle.length > 200 || expectedTitle.startsWith('--'))) {
  fs.writeSync(1, JSON.stringify({ code: 1, error: 'PAGE_TITLE_INVALID', message: '--expected-title 需要非空且不超过200字符的标题' }) + '\n');
  process.exit(1);
}
const requireLiveData = args.includes('--require-live-data');
const requireBrowser = args.includes('--require-browser') || expectedTitle !== null || requireLiveData;
const profileIdx = args.indexOf('--profile');
const profileName = profileIdx >= 0 ? args[profileIdx + 1] : 'full';
const minVisibleFontIdx = args.indexOf('--min-visible-font-px');
const minVisibleFontPx = minVisibleFontIdx >= 0 ? Number(args[minVisibleFontIdx + 1]) : 0;
if (minVisibleFontIdx >= 0 && (!Number.isFinite(minVisibleFontPx) || minVisibleFontPx <= 0)) {
  fs.writeSync(1, JSON.stringify({ code: 1, error: 'INVALID_MIN_VISIBLE_FONT', message: '--min-visible-font-px 必须是正数' }) + '\n');
  process.exit(1);
}
let verificationProfile;
try {
  verificationProfile = resolveVerificationProfile(profileName);
} catch (err) {
  fs.writeSync(1, JSON.stringify({ code: 1, error: err.code || 'UNKNOWN_VERIFICATION_PROFILE', message: err.message }) + '\n');
  process.exit(1);
}
const cardRuntimeStructureOnly = args.includes('--card-runtime-structure-only');
const cardRuntimeOnly = !cardRuntimeStructureOnly && (args.includes('--card-runtime-only') || verificationProfile.cardRuntimeOnly);
const cardRuntime = args.includes('--card-runtime') || cardRuntimeOnly || cardRuntimeStructureOnly;
if (expectedTitle !== null && (cardRuntimeOnly || cardRuntimeStructureOnly)) {
  fs.writeSync(1, JSON.stringify({ code: 1, error: 'EXPECTED_TITLE_FULL_PAGE_REQUIRED', message: '标题验收需要整页浏览器检查，不能只验收卡片' }) + '\n');
  process.exit(1);
}
if (requireLiveData && (cardRuntimeOnly || cardRuntimeStructureOnly)) {
  fs.writeSync(1, JSON.stringify({code:1,error:'LIVE_FULL_PAGE_REQUIRED',message:'实时验收必须检查完整页面的真实请求'})+'\n');
  process.exit(1);
}
const requireCardVisualContract = args.includes('--require-card-visual-contract');
const cardScreenshotIdx = args.indexOf('--card-screenshot');
const cardScreenshotPath = cardScreenshotIdx >= 0 ? args[cardScreenshotIdx + 1] : '';
const manifestIdx = args.indexOf('--manifest');
const manifestPath = manifestIdx >= 0 ? args[manifestIdx + 1] : '';
const reportFileIdx = args.indexOf('--report-file');
const reportFile = reportFileIdx >= 0 ? args[reportFileIdx + 1] : '';
const verbose = args.includes('--verbose');
const compactMode = args.includes('--compact') || !verbose;
const noLiveCache = args.includes('--no-live-cache');
const extraViewports = [];
try {
  for (let i = 0; i < args.length; i += 1) {
    if (args[i] === '--extra-viewport') extraViewports.push(parseExtraViewport(args[i + 1], extraViewports.length + 1));
  }
} catch (err) {
  fs.writeSync(1, JSON.stringify({ code: 1, error: err.code || 'INVALID_EXTRA_VIEWPORT', message: err.message }) + '\n');
  process.exit(1);
}
const policyIndex=args.indexOf('--managed-bindings');
let managedPolicy=null;
if (policyIndex>=0) {
  try { managedPolicy=bindingPolicy(JSON.parse(args[policyIndex+1])); }
  catch {fs.writeSync(1,JSON.stringify({code:1,error:'INVALID_MANAGED_BINDINGS'})+'\n');process.exit(1);}
}
const valueFlags = new Set(['--managed-bindings','--manifest', '--profile', '--card-screenshot', '--extra-viewport', '--min-visible-font-px', '--expected-title', '--report-file']);
const positionals = [];
for (let i = 0; i < args.length; i += 1) {
  const arg = args[i];
  if (valueFlags.has(arg)) {
    i += 1;
    continue;
  }
  if (arg.startsWith('--')) continue;
  positionals.push(arg);
}
const target = positionals[0];

const VIEWPORTS = [...verificationProfile.viewports, ...extraViewports];

function sanitizeBrowserText(value) {
  return String(value || '')
    .replace(/https?:\/\/[^\s)'"<>]+/gi, '[URL]')
    .replace(/((?:signature|api_key|access_token|authorization)["'\s]*[:=]["'\s]*)([^"'\s,}]+)/gi, '$1[REDACTED]')
    .replace(/([?&](?:x-amz-[^=]+|signature)\s*=)[^&\s]+/gi, '$1[REDACTED]');
}

async function emit(obj) {
  // Wait for the stream callback, including backpressure and partial socket
  // writes, before process.exit can discard queued diagnostic bytes.
  await new Promise((resolve, reject) => {
    process.stdout.write(JSON.stringify(obj, null, 2) + '\n', error => error ? reject(error) : resolve());
  });
}

async function fail(message) {
  await emit({ code: 1, message });
  process.exit(1);
}

if (!target) {
  await fail('用法: node scripts/verify_page.mjs <html_file_or_url> [--profile full|fork-local|public-smoke|ui-refinement|live-only] [--extra-viewport [name:]WIDTHxHEIGHT] [--min-visible-font-px N] [--manifest manifest.json] [--require-browser] [--card-runtime] [--card-runtime-only] [--card-runtime-structure-only] [--require-card-visual-contract] [--card-screenshot output.png]');
}

function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

// R4-M1 (V2)：本地多视口单页热切换（QBV_R4_FAST_VIEWPORT，默认 1）。
// 桌面视口冷加载后，其余视口复用同一 page 热切换（setViewportSize + resize
// 事件 + 布局稳定等待），仅第一个 ≤340px 窄屏保留一次独立冷加载；
// 公网 URL 验收全程保持完整冷加载不变。设 QBV_R4_FAST_VIEWPORT=0 回退。
function fastViewportSwitchEnabled() {
  return !/^(0|false|off|no)$/i.test(String(process.env.QBV_R4_FAST_VIEWPORT ?? '1').trim());
}

function isUrl(v) {
  return /^https?:\/\//i.test(v);
}

function splitLocalTarget(v) {
  const hashIndex = v.indexOf('#');
  const beforeHash = hashIndex >= 0 ? v.slice(0, hashIndex) : v;
  const hash = hashIndex >= 0 ? v.slice(hashIndex) : '';
  const queryIndex = beforeHash.indexOf('?');
  if (queryIndex < 0) return { file: beforeHash, search: '', hash };
  return {
    file: beforeHash.slice(0, queryIndex),
    search: beforeHash.slice(queryIndex),
    hash,
  };
}

function targetUrl(v) {
  if (isUrl(v)) return v;
  const parts = splitLocalTarget(v);
  const abs = path.isAbsolute(parts.file) ? parts.file : path.resolve(process.cwd(), parts.file);
  const url = new URL(pathToFileURL(abs).href);
  url.search = parts.search;
  url.hash = parts.hash;
  return url.href;
}

// Public URL reads: bounded timeout, at most FETCH_ATTEMPTS tries, fixed backoff.
// Env overrides exist only so tests do not wait the production backoff.
function envNumber(name, fallback) {
  const value = Number(process.env[name]);
  return Number.isFinite(value) && value >= 0 ? value : fallback;
}
const FETCH_TIMEOUT_MS = envNumber('QBV_VERIFY_FETCH_TIMEOUT_MS', 20000);
const FETCH_ATTEMPTS = Math.max(1, Math.min(3, Math.floor(envNumber('QBV_VERIFY_FETCH_ATTEMPTS', 3))));
const FETCH_BACKOFF_MS = String(process.env.QBV_VERIFY_FETCH_BACKOFF_MS || '2000,5000,10000')
  .split(',').map(Number).filter(n => Number.isFinite(n) && n >= 0);
// Server-provided Retry-After is honored up to this cap; a longer delay stops retrying.
const RETRY_AFTER_CAP_MS = envNumber('QBV_VERIFY_RETRY_AFTER_CAP_MS', 30000);
// 408 timeout, 425 too early, 429 rate limited and 5xx are transient; other 4xx are content answers.
const RETRYABLE_STATUS = new Set([408, 425, 429, 500, 502, 503, 504]);

class HtmlFetchError extends Error {
  constructor(message, attempts) {
    super(message);
    this.attempts = attempts;
    this.network = attempts.every(item => item.network);
  }
}

function describeFetchError(err) {
  const cause = err && err.cause ? err.cause : {};
  const detail = {
    error: sanitizeBrowserText(err && err.name === 'TimeoutError' ? `timeout after ${FETCH_TIMEOUT_MS}ms` : (err && err.message) || String(err)),
  };
  for (const key of ['code', 'errno', 'syscall', 'hostname']) {
    if (cause[key] !== undefined && cause[key] !== null && cause[key] !== '') detail[key] = cause[key];
  }
  if (!detail.code && err && (err.name === 'TimeoutError' || err.name === 'AbortError')) detail.code = 'ETIMEDOUT';
  if (cause && cause.message && cause.message !== detail.error) detail.cause = sanitizeBrowserText(cause.message);
  return detail;
}

function retryAfterMs(value) {
  if (!value) return null;
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds >= 0) return seconds * 1000;
  const at = Date.parse(value);
  return Number.isFinite(at) ? Math.max(0, at - Date.now()) : null;
}

function fetchFailureText(attempts) {
  return attempts.map(item => {
    const parts = [item.status ? `HTTP ${item.status}` : item.error];
    for (const key of ['code', 'errno', 'syscall', 'hostname']) if (item[key] !== undefined) parts.push(`${key}=${item[key]}`);
    return `#${item.attempt} ${parts.join(' ')}`;
  }).join('; ');
}

async function fetchPublicHtml(url) {
  const attempts = [];
  for (let attempt = 1; attempt <= FETCH_ATTEMPTS; attempt += 1) {
    const started = Date.now();
    let waitMs = FETCH_BACKOFF_MS[Math.min(attempt - 1, FETCH_BACKOFF_MS.length - 1)] ?? 0;
    try {
      const resp = await fetch(url, { signal: AbortSignal.timeout(FETCH_TIMEOUT_MS), redirect: 'follow' });
      if (resp.ok) return { html: await resp.text(), attempts };
      const record = { attempt, status: resp.status, error: `HTTP ${resp.status}`, network: RETRYABLE_STATUS.has(resp.status), elapsed_ms: Date.now() - started };
      attempts.push(record);
      if (!RETRYABLE_STATUS.has(resp.status)) break;
      const serverDelay = retryAfterMs(resp.headers.get('retry-after'));
      if (serverDelay !== null) {
        record.retry_after_ms = serverDelay;
        if (serverDelay > RETRY_AFTER_CAP_MS) { record.stopped = 'retry_after_exceeds_cap'; break; }
        waitMs = Math.max(waitMs, serverDelay);
      }
    } catch (err) {
      attempts.push({ attempt, ...describeFetchError(err), network: true, elapsed_ms: Date.now() - started });
    }
    if (attempt < FETCH_ATTEMPTS) await delay(waitMs);
  }
  throw new HtmlFetchError(`公开页面 HTML 读取失败（${attempts.length} 次）: ${fetchFailureText(attempts)}`, attempts);
}

async function readHtml(v) {
  if (isUrl(v)) return (await fetchPublicHtml(v)).html;
  const parts = splitLocalTarget(v);
  const abs = path.isAbsolute(parts.file) ? parts.file : path.resolve(process.cwd(), parts.file);
  return fs.readFileSync(abs, 'utf8');
}

function staticChecks(html) {
  const problems = publicPreviewContextProblems(html);
  const placeholders = ['QB_SHARED_', 'replace_with_signature', 'pkg_replace', '__PLACEHOLDER__'];
  for (const token of placeholders) {
    if (html.includes(token)) problems.push(`占位符残留: ${token}`);
  }
  if (!/<h1\b[^>]*>[\s\S]*?<\/h1>/i.test(html)) problems.push('缺少 <h1>');
  if (/<script\s+src=["'][^"']*(assets\/data-kernel|assets\/qr-mini|templates\/_shared)/i.test(html)) {
    problems.push('仍引用本地运行时脚本，未内联公共资源');
  }
  const stockConfigText = firstTaggedBlock(html, 'script', 'data-qbv-stock-instance');
  if (stockConfigText) {
    try {
      const stockConfig = JSON.parse(stockConfigText);
      if (stockConfig?.version === 'stock_analysis_instance_v1') {
        for (const match of html.matchAll(/\bconst\s+BOOT\s*=\s*(\{[\s\S]*?\});/g)) {
          try {
            const boot = JSON.parse(match[1]);
            if ((boot?.panels || []).some(panel => String(panel?.target_selector || '').trim() === '#priceChart')) {
              problems.push('STOCK_CHART_OWNER_CONFLICT: stock 原生 runtime 与 panel_block 同时接管 #priceChart');
              break;
            }
          } catch {}
        }
      }
    } catch {}
  }
  problems.push(...staticImageProblems(html));
  const hasPackage = /(?:["']?(?:package_id|packageId)["']?)\s*:\s*["'][^"']+["']/.test(html);
  return { ok: problems.length === 0, problems, hasPackage };
}

function firstTaggedBlock(html, tag, marker) {
  const re = new RegExp(`<${tag}\\b(?=[^>]*\\b${marker}\\b)[^>]*>([\\s\\S]*?)<\\/${tag}>`, 'i');
  const match = re.exec(html || '');
  return match ? match[1].trim() : '';
}

function sseUrl(endpoint) {
  return new URL('/skill/queryFormulaPackage', endpoint).toString();
}

function manifestPackages(manifest) {
  const list = [];
  if (Array.isArray(manifest?.packages)) {
    manifest.packages.forEach((item, index) => {
      if (!item || typeof item !== 'object') return;
      const endpoint = item.endpoint || manifest.endpoint;
      const packageId = item.package_id || item.packageId;
      const signature = item.signature;
      if (!endpoint || !packageId || !signature) return;
      list.push({
        role: item.role || `package_${index + 1}`,
        endpoint,
        package_id: packageId,
        signature,
        outputs: Array.isArray(item.outputs) ? item.outputs : [],
      });
    });
  }
  if (list.length) return list;
  if (manifest?.endpoint && manifest?.package_id && manifest?.signature) {
    return [{
      role: 'default',
      endpoint: manifest.endpoint,
      package_id: manifest.package_id,
      signature: manifest.signature,
      outputs: Array.isArray(manifest.required_outputs) ? manifest.required_outputs : [],
    }];
  }
  return [];
}

async function parseSseOutputs(resp, expectedOutputs = []) {
  const outputs = {};
  if (!resp.body) return outputs;
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  const expected = new Set(expectedOutputs || []);
  function hasExpectedOutputs() {
    if (!expected.size) return false;
    for (const key of expected) {
      if (outputs[key] == null) return false;
    }
    return true;
  }
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r/g, '');
    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() || '';
    for (const block of blocks) {
      let event = '';
      const lines = [];
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim();
        else if (line.startsWith('data:')) lines.push(line.slice(5).replace(/^ /, ''));
      }
      if (event !== 'result' || !lines.length) continue;
      try {
        const payload = JSON.parse(lines.join('\n'));
        if (payload.output) outputs[payload.output] = payload;
      } catch {}
      if (hasExpectedOutputs()) {
        try {
          await reader.cancel();
        } catch {}
        return outputs;
      }
    }
  }
  return outputs;
}

function countLongDash(text) {
  return ((text || '').match(/—/g) || []).length;
}

async function artifactHydrateChecks(template, style, runtimeScript, outputs, options = {}) {
  const result = { checked: false, skipped: false, reason: '', text: '', sizes: [], problems: [] };
  const pw = await loadPlaywright();
  if (!pw) {
    result.skipped = true;
    result.reason = 'playwright package is not available';
    if (options.requireBrowser) result.problems.push(`card artifact 独立 hydrate 未执行: ${result.reason}`);
    return result;
  }

  let browser;
  try {
    browser = await launchPlaywrightBrowser(pw);
    const page = await browser.newPage({ viewport: { width: 720, height: 540 } });
    const sizes = [
      { label: '720x540', width: 720, height: 540 },
      { label: '410x308', width: 410, height: 308 },
      { label: '320x240', width: 320, height: 240 },
    ];
    const hydratedSizes = [];
    for (const size of sizes) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.setContent(`<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <style>html,body{margin:0;width:${size.width}px;height:${size.height}px;overflow:hidden}#root{width:${size.width}px;height:${size.height}px}</style>
  <style data-qb-card-style>${style}</style>
</head>
<body>
  <div id="root"></div>
  <template data-qb-card-template>${template}</template>
  <script>${runtimeScript.replace(/<\/script/gi, '<\\/script')}<\/script>
</body>
</html>`, { waitUntil: 'load' });
      const hydrated = await page.evaluate((cardOutputs) => {
      const root = document.getElementById('root');
      const runtime = window.QBCardRuntimeV1;
      if (runtime && typeof runtime.mount === 'function') {
        const mounted = runtime.mount(root, { outputs: cardOutputs || {} });
        if (mounted && typeof mounted.hydrate === 'function') mounted.hydrate(cardOutputs || {});
      } else {
        const templateEl = document.querySelector('template[data-qb-card-template]');
        if (templateEl) root.replaceChildren(templateEl.content.cloneNode(true));
        if (runtime && typeof runtime.hydrate === 'function') runtime.hydrate(root, cardOutputs || {});
      }
      function visibleText(scope) {
        const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT, {
          acceptNode(node) {
            const parent = node.parentElement;
            if (!parent) return NodeFilter.FILTER_REJECT;
            const tag = parent.tagName.toLowerCase();
            if (tag === 'style' || tag === 'script' || tag === 'template') return NodeFilter.FILTER_REJECT;
            const text = (node.nodeValue || '').trim();
            return text ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
          },
        });
        const parts = [];
        while (walker.nextNode()) parts.push(walker.currentNode.nodeValue.trim());
        return parts.join(' ').replace(/\s+/g, ' ').trim();
      }
      const card = root.querySelector('[data-qb-live-card]');
      const rect = card ? card.getBoundingClientRect() : null;
      return {
        runtimePresent: !!(runtime && typeof runtime.hydrate === 'function'),
        rootHasCard: !!card,
        ready: card?.getAttribute('data-qb-card-ready') === 'true',
        text: visibleText(root),
        rect: rect ? { width: rect.width, height: rect.height } : null,
        overflow: card ? {
          scrollWidth: card.scrollWidth,
          clientWidth: card.clientWidth,
          scrollHeight: card.scrollHeight,
          clientHeight: card.clientHeight,
        } : null,
      };
      }, outputs || {});
      hydrated.label = size.label;
      hydratedSizes.push(hydrated);
      if (options.screenshotPath && size.label === '720x540' && hydrated.rootHasCard) {
        const screenshotAbs = path.isAbsolute(options.screenshotPath)
          ? options.screenshotPath
          : path.resolve(process.cwd(), options.screenshotPath);
        fs.mkdirSync(path.dirname(screenshotAbs), { recursive: true });
        await page.locator('#root [data-qb-live-card]').screenshot({ path: screenshotAbs, type: 'png' });
        result.screenshot = screenshotAbs;
      }
    }
    const hydrated = hydratedSizes[0] || {};
    result.checked = true;
    result.sizes = hydratedSizes.map(item => ({
      label: item.label,
      rect: item.rect || null,
      overflow: item.overflow || null,
      text_length: (item.text || '').length,
    }));
    result.text = hydrated.text || '';
    for (const item of hydratedSizes) {
      if (!item.runtimePresent) result.problems.push(`card runtime 独立 hydrate 未暴露 hydrate(root, outputs) (${item.label})`);
      if (!item.rootHasCard) result.problems.push(`card artifact 独立 hydrate 后缺少 data-qb-live-card 根节点 (${item.label})`);
      if (!item.ready) result.problems.push(`card artifact 独立 hydrate 后未进入 ready 状态 (${item.label})`);
      if (!item.text || item.text.length < 6) result.problems.push(`card artifact 独立 hydrate 后内容疑似空白 (${item.label})`);
      // A real strategy position can legitimately be 0.0%. Only explicit
      // loading copy or repeated em-dash placeholders indicate stale hydrate.
      if (/待更新|取数中|判断生成中/.test(item.text) || countLongDash(item.text) >= 3) {
        result.problems.push(`card artifact 独立 hydrate 后仍含长期占位态 (${item.label})`);
      }
      if (item.overflow) {
        const xOverflow = item.overflow.scrollWidth > item.overflow.clientWidth + 2;
        const yOverflow = item.overflow.scrollHeight > item.overflow.clientHeight + 2;
        if (xOverflow || yOverflow) {
          result.problems.push(
            `card artifact 独立 hydrate 后内容溢出 (${item.label}): ${item.overflow.scrollWidth}x${item.overflow.scrollHeight} > ${item.overflow.clientWidth}x${item.overflow.clientHeight}`,
          );
        }
      }
    }
    return result;
  } catch (err) {
    result.skipped = true;
    result.reason = err && err.message ? err.message : String(err);
    if (options.requireBrowser) result.problems.push(`card artifact 独立 hydrate 失败: ${result.reason}`);
    return result;
  } finally {
    if (browser) {
      try {
        await browser.close();
      } catch {}
    }
  }
}

async function cardRuntimeChecks(html, options = {}) {
  const problems = [];
  // G3 (gate governance): card visual-contract style findings travel as
  // warnings unless the profile requires the strict visual contract.
  const warnings = [];
  const template = firstTaggedBlock(html, 'template', 'data-qb-card-template');
  const style = firstTaggedBlock(html, 'style', 'data-qb-card-style');
  const manifestText = firstTaggedBlock(html, 'script', 'data-qb-card-manifest');
  const runtimeScript = firstTaggedBlock(html, 'script', 'data-qb-card-runtime');
  let manifest = null;
  let sampledOutputs = null;
  let artifactHydrate = {
    checked: false,
    skipped: true,
    reason: options.structureOnly ? 'structure-only 预检不取数、不执行 hydrate' : 'card artifact 不完整，跳过独立 hydrate',
    text: '',
    problems: [],
  };

  if (!template) problems.push('缺少 template[data-qb-card-template]');
  else if (!/\bdata-qb-live-card\b/i.test(template)) problems.push('card template 缺少 data-qb-live-card 根标记');
  if (!style) problems.push('缺少 style[data-qb-card-style]');
  if (!manifestText) {
    problems.push('缺少 script[type="application/json"][data-qb-card-manifest]');
  } else {
    try {
      manifest = JSON.parse(manifestText);
    } catch (err) {
      problems.push(`card manifest JSON 解析失败: ${err && err.message ? err.message : err}`);
    }
  }
  if (!runtimeScript) {
    problems.push('缺少 script[data-qb-card-runtime]');
  } else {
    if (!/window\.QBCardRuntimeV1\b/.test(runtimeScript)) problems.push('card runtime 未暴露 window.QBCardRuntimeV1');
    if (!/data-qb-card-ready/.test(runtimeScript)) problems.push('card runtime 未声明 hydrate ready 标记');
    if (/\b(fetch|XMLHttpRequest|EventSource)\b|queryFormulaPackage/i.test(runtimeScript)) {
      problems.push('card runtime 不应自动发起取数请求');
    }
    if (/sourceCard\s*\(/.test(runtimeScript) || /document\.querySelectorAll\(\s*["']\[data-qb-live-card\]/.test(runtimeScript)) {
      problems.push('card runtime 依赖完整页面 DOM/源 card，不能作为官网独立 artifact 运行');
    }
  }

  if (manifest) {
    const required = ['version', 'kind', 'required_outputs', 'aspect_ratio'];
    for (const key of required) {
      if (manifest[key] === undefined || manifest[key] === null || manifest[key] === '') problems.push(`card manifest 缺少 ${key}`);
    }
    const packages = manifestPackages(manifest);
    if (!packages.length) problems.push('card manifest 缺少 package_id/signature/endpoint 或 packages[]');
    if (manifest.kind !== 'embedded-card-v1') problems.push(`card manifest kind 不支持: ${manifest.kind}`);
    if (manifest.version !== '1.1.0') problems.push(`card manifest version 不支持: ${manifest.version}`);
    if (manifest.aspect_ratio !== '4/3') problems.push(`card manifest aspect_ratio 不支持: ${manifest.aspect_ratio}`);
    // thumbnail_url 的整页缩略图能力已下线，但历史脏 manifest 仍可能带它，继续拒绝
    for (const imageField of ['card_snapshot_url', 'thumbnail_url']) {
      if (Object.prototype.hasOwnProperty.call(manifest, imageField)) {
        problems.push(`card manifest 不得包含服务端图片字段: ${imageField}`);
      }
    }
    if (!Array.isArray(manifest.required_outputs) || manifest.required_outputs.length === 0) {
      problems.push('card manifest required_outputs 必须是非空数组');
    } else {
      const normalizedOutputs = manifest.required_outputs.map(value => String(value || '').trim());
      if (normalizedOutputs.some(value => !value) || new Set(normalizedOutputs).size !== normalizedOutputs.length) {
        problems.push('card manifest required_outputs 必须是非空且不重复的字符串');
      }
    }
    if (!options.structureOnly && Array.isArray(manifest.required_outputs) && manifest.required_outputs.length > 0 && packages.length) {
      sampledOutputs = {};
      for (const pkg of packages) {
        const expected = (pkg.outputs && pkg.outputs.length ? pkg.outputs : manifest.required_outputs)
          .filter(key => manifest.required_outputs.includes(key));
        if (!expected.length) continue;
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 60000);
        try {
          const resp = await fetch(sseUrl(pkg.endpoint), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
            signal: controller.signal,
            body: JSON.stringify({
              package_id: pkg.package_id,
              signature: pkg.signature,
              outputs: expected,
            }),
          });
          if (!resp.ok) {
            problems.push(`card required_outputs 取数失败(${pkg.role}): HTTP ${resp.status}`);
          } else {
            const outputs = await parseSseOutputs(resp, expected);
            Object.assign(sampledOutputs, outputs);
          }
        } catch (err) {
          problems.push(`card required_outputs 取数异常(${pkg.role}): ${err && err.message ? err.message : err}`);
        } finally {
          clearTimeout(timeout);
        }
      }
      const missing = manifest.required_outputs.filter(key => sampledOutputs[key] == null);
      if (missing.length) {
        problems.push(`card manifest required_outputs 不存在或未返回: ${missing.slice(0, 12).join(', ')}`);
      }
      const truncated = manifest.required_outputs.filter(key => truncatedFullColumn(sampledOutputs[key]));
      if (truncated.length) {
        problems.push(`card manifest required_outputs 存在被后端截断的 last_column_full 输出: ${truncated.slice(0, 12).join(', ')}（请省略或调大 max_rows 并核查 allow_zero_values）`);
      }
    }
    const cardContractFindings = cardVisualContractProblems(template, manifest);
    if (options.requireVisualContract === true || process.env.STRICT_QUALITY_GATE === '1') problems.push(...cardContractFindings);
    else warnings.push(...cardContractFindings.map(finding => `卡片视觉提示：${finding}`));
  }

  if (!options.structureOnly && template && style && runtimeScript && sampledOutputs) {
    artifactHydrate = await artifactHydrateChecks(template, style, runtimeScript, sampledOutputs, options);
    if (artifactHydrate.problems.length) problems.push(...artifactHydrate.problems);
  }

  return {
    ok: problems.length === 0,
    problems,
    warnings,
    artifact_hydrate: artifactHydrate,
    manifest: manifest ? {
      version: manifest.version || '',
      kind: manifest.kind || '',
      required_outputs: Array.isArray(manifest.required_outputs) ? manifest.required_outputs : [],
      package_count: manifestPackages(manifest).length,
      aspect_ratio: manifest.aspect_ratio || '',
    } : null,
  };
}

async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch {}
  for (const root of playwrightSearchRoots()) {
    const candidates = [path.join(root, 'playwright', 'package.json')];
    const pnpmRoot = path.join(root, '.pnpm');
    if (fs.existsSync(pnpmRoot)) {
      try {
        for (const name of fs.readdirSync(pnpmRoot)) {
          if (name.startsWith('playwright@')) {
            candidates.push(path.join(pnpmRoot, name, 'node_modules', 'playwright', 'package.json'));
          }
        }
      } catch {}
    }
    for (const pkg of candidates) {
      if (!fs.existsSync(pkg)) continue;
      try {
        const requireFromPlaywright = createRequire(pkg);
        return requireFromPlaywright('playwright');
      } catch {}
    }
  }
  return null;
}

async function launchPlaywrightBrowser(pw, relaxSecurity = false) {
  // fork-local 本地 file://(origin=null) 专用：放开同源策略让真实 package/grant 取数能跑完渲染。
  // 仅在 relaxSecurity(fork-local) 时启用，public-smoke 仍用浏览器默认安全策略。
  const relaxArgs = relaxSecurity
    ? ['--disable-web-security', '--disable-features=IsolateOrigins,site-per-process']
    : [];
  const attempts = playwrightLaunchAttempts(findBrowser(), relaxArgs);
  const errors = [];
  for (const options of attempts) {
    try {
      return await pw.chromium.launch(options);
    } catch (err) {
      errors.push(err && err.message ? err.message : String(err));
    }
  }
  throw new Error(errors.join(' | '));
}

async function prepareImagesExpression() {
  const images = Array.from(document.images || []);
  const isPendingRuntimeImage = img => (
    img.hasAttribute('data-qb-runtime-src')
    && !String(img.getAttribute('src') || '').trim()
  );
  const verifiableImages = images.filter(img => !isPendingRuntimeImage(img));
  for (const img of verifiableImages) {
    if (/^data:image\//i.test(img.currentSrc || img.src || '')) continue;
    img.loading = 'eager';
    try { img.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch {}
  }
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await Promise.all(verifiableImages.map(async img => {
    if (/^data:image\//i.test(img.currentSrc || img.src || '')) return;
    try { if (typeof img.decode === 'function') await img.decode(); } catch {}
  }));
  const managed = verifiableImages.filter(img => /^https:\/\/pages\.quantbuddy\.cn\/pages\/assets\/[^/]+\/asset_[0-9a-f]{24}\.webp(?:[?#].*)?$/i.test(img.currentSrc || img.src || ''));
  const posterTarget = document.querySelector('[data-qb-poster-target]');
  let posterCanvasExportable = managed.length === 0;
  const shareTrigger = document.getElementById('shareBtn') || document.getElementById('qbHeaderFallbackShare');
  const shareApi = window.QBShareShell && typeof window.QBShareShell.open === 'function'
    ? window.QBShareShell.open.bind(window.QBShareShell) : null;
  if (managed.length && (shareTrigger || shareApi)) {
    try {
      if (shareApi) shareApi();
      else shareTrigger.click();
      const deadline = Date.now() + 10000;
      while (Date.now() < deadline) {
        const preview = document.getElementById('sharePosterImage');
        if (preview && /^data:image\/png/i.test(preview.src || '')) break;
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      const canvas = document.getElementById('sharePosterCanvas');
      posterCanvasExportable = !!(canvas && canvas.width > 0 && canvas.height > 0 && /^data:image\/png/i.test(canvas.toDataURL('image/png')));
      const close = document.getElementById('closePoster');
      if (close) close.click();
    } catch {
      posterCanvasExportable = false;
    }
  }
  return {
    total: images.length,
    runtimePending: images.length - verifiableImages.length,
    checked: verifiableImages.filter(img => !/^data:image\//i.test(img.currentSrc || img.src || '')).length,
    broken: verifiableImages
      .filter(img => !/^data:image\//i.test(img.currentSrc || img.src || '') && (!img.complete || Number(img.naturalWidth || 0) <= 0))
      .map(img => ({ src: img.currentSrc || img.src || '', complete: !!img.complete, naturalWidth: Number(img.naturalWidth || 0) })),
    managedTotal: managed.length,
    managedInPosterTarget: managed.filter(img => !!posterTarget && posterTarget.contains(img)).length,
    posterCanvasExportable,
  };
}

async function shareModalChecksExpression() {
  const byId = id => document.getElementById(id);
  const ids = ['sharePosterModal', 'copyLink', 'copyPoster', 'downloadPoster', 'closePoster'];
  const missing = ids.filter(id => !byId(id));
  const shareTrigger = byId('shareBtn') || byId('qbHeaderFallbackShare');
  const shareApi = window.QBShareShell && typeof window.QBShareShell.open === 'function'
    ? window.QBShareShell.open.bind(window.QBShareShell)
    : null;
  if (!shareTrigger && !shareApi) missing.unshift('shareTrigger');
  if (missing.length) return { checked: true, present: false, missing };

  const statusText = () => String(byId('sharePosterStatus')?.textContent || '').trim();
  const waitUntil = async (predicate, timeoutMs = 10000) => {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (predicate()) return true;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    return false;
  };
  const visible = el => {
    if (!el) return false;
    const style = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity || 1) !== 0
      && rect.width > 1 && rect.height > 1;
  };
  const controlInfo = el => {
    const rect = el.getBoundingClientRect();
    const x = Math.min(window.innerWidth - 1, Math.max(0, rect.left + rect.width / 2));
    const y = Math.min(window.innerHeight - 1, Math.max(0, rect.top + rect.height / 2));
    const hit = document.elementFromPoint(x, y);
    return {
      id: el.id,
      width: Number(rect.width.toFixed(2)),
      height: Number(rect.height.toFixed(2)),
      left: Number(rect.left.toFixed(2)),
      top: Number(rect.top.toFixed(2)),
      visible: visible(el),
      withinViewport: rect.left >= -1 && rect.top >= -1 && rect.right <= window.innerWidth + 1 && rect.bottom <= window.innerHeight + 1,
      reachable: !!hit && (hit === el || el.contains(hit)),
    };
  };

  const initialScrollY = window.scrollY;
  if (shareTrigger) shareTrigger.click();
  else shareApi();
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await waitUntil(() => !byId('copyPoster').disabled && !byId('downloadPoster').disabled, 10000);

  const modal = byId('sharePosterModal');
  const posterImage = byId('sharePosterImage');
  const posterCanvas = byId('sharePosterCanvas');
  const posterReady = /^data:image\/png/i.test(String(posterImage?.src || ''))
    && Number(posterCanvas?.width || 0) > 0
    && Number(posterCanvas?.height || 0) > 0;
  const dialog = modal.querySelector('.share-dialog');
  const dialogRect = dialog?.getBoundingClientRect();
  const opened = modal.getAttribute('aria-hidden') === 'false' && modal.classList.contains('open');
  const buttons = ['copyLink', 'copyPoster', 'downloadPoster', 'closePoster'].map(id => controlInfo(byId(id)));
  const columnCount = new Set(buttons.map(item => Math.round(item.left))).size;
  const outcomes = {};

  byId('copyLink').click();
  await waitUntil(() => /复制|地址栏/.test(statusText()), 1000);
  outcomes.copyLink = /复制|地址栏/.test(statusText());

  byId('copyPoster').click();
  await waitUntil(() => /复制图片|右键预览图|下载 PNG/.test(statusText()), 2000);
  outcomes.copyPoster = /复制图片|右键预览图|下载 PNG/.test(statusText());

  let downloadTriggered = false;
  const captureDownload = event => {
    const anchor = event.target?.closest?.('a[download]');
    if (anchor) downloadTriggered = true;
  };
  document.addEventListener('click', captureDownload, true);
  byId('downloadPoster').click();
  await waitUntil(() => /下载 PNG/.test(statusText()), 1000);
  document.removeEventListener('click', captureDownload, true);
  outcomes.downloadPoster = downloadTriggered && /下载 PNG/.test(statusText());

  byId('closePoster').click();
  await new Promise(resolve => requestAnimationFrame(resolve));
  outcomes.closePoster = modal.getAttribute('aria-hidden') === 'true' && !modal.classList.contains('open');

  return {
    checked: true,
    present: true,
    opened,
    posterReady,
    dialogWithinViewport: !!dialogRect && dialogRect.left >= -1 && dialogRect.top >= -1
      && dialogRect.right <= window.innerWidth + 1 && dialogRect.bottom <= window.innerHeight + 1,
    pageScrollStable: Math.abs(window.scrollY - initialScrollY) <= 1,
    buttons,
    columnCount,
    outcomes,
  };
}

async function shareShellHeaderChecksExpression(fastMode = false) {
  const inspect = () => {
    const host = document.querySelector('[data-qb-live-page-header-host]');
    const frame = document.getElementById('qbLivePageHeaderFrame');
    const fallback = document.querySelector('[data-qb-live-page-header-fallback]');
    const present = !!(host || frame);
    const visible = el => {
      if (!el) return false;
      const style = getComputedStyle(el);
      const rect = el.getBoundingClientRect();
      return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity || 1) !== 0
        && rect.width > 1 && rect.height > 1;
    };
    const frameRect = frame?.getBoundingClientRect();
    const src = String(frame?.getAttribute('src') || '');
    let officialUrl = false;
    let paramsValid = false;
    try {
      const parsed = new URL(src);
      const pageId = (location.pathname.match(/page_([0-9a-f]{24})\.html/i) || [])[1];
      const bridge = document.querySelector('script[src$="/asset-info-bridge.js"]');
      const bridgeOrigin = bridge ? new URL(bridge.src).origin : null;
      officialUrl = ['https://www.quantbuddy.cn', 'https://test.quantbuddy.cn'].includes(parsed.origin)
        && !parsed.username && !parsed.password && parsed.pathname === '/embed/live-page-header'
        && (!bridgeOrigin || bridgeOrigin === parsed.origin);
      paramsValid = !!pageId
        && parsed.searchParams.get('page_id') === `page_${pageId}`
        && parsed.searchParams.get('page_url') === location.href
        && parsed.searchParams.get('parent_origin') === location.origin;
    } catch {}
    const fallbackVisible = !!(fallback && visible(fallback));
    const buttons = fallback ? [...fallback.querySelectorAll('button')].filter(visible) : [];
    const headerState = host ? String(host.getAttribute('data-qb-header-state') || '') : '';
    return {
      checked: true,
      present,
      fallback: { visible: fallbackVisible, hostVisible: !!(host && visible(host)), buttonCount: buttons.length },
      iframe: {
        src,
        officialUrl,
        paramsValid,
        visible: !!(frame && visible(frame)),
        width: Number(frameRect?.width || 0),
        height: Number(frameRect?.height || 0),
        readyStateAvailable: ['loading', 'ready', 'fallback'].includes(headerState),
        ready: headerState === 'ready',
      },
    };
  };
  // A local file:// target never has a public embed iframe to wait for; skip
  // the up-to-6s polling window unless the profile explicitly requires the
  // full share-shell header contract.
  const deadline = Date.now() + (fastMode ? 0 : 6000);
  let result = inspect();
  while (Date.now() < deadline && !result.fallback.visible && result.iframe.ready !== true) {
    await new Promise(resolve => setTimeout(resolve, 100));
    result = inspect();
  }
  return inspect();
}

// Cross-viewport replay cache for live data requests (Playwright path only).
// Key: (method, url, postData). Only a first-viewport HTTP 200 response whose
// parsed business_ok === true is cached; failures are never replayed.
function liveCacheKey(req) {
  return `${req.method()}\n${req.url()}\n${req.postData() ?? ''}`;
}

async function playwrightBrowserChecks(pw, url, options = {}) {
  const browser = await launchPlaywrightBrowser(pw, options.relaxSecurity);
  const results = [];
  const consoleErrors = [];
  const nonCoreWarnings = [];
  const imageNetworkErrors = [];
  const headerResponses = [];
  const viewports = VIEWPORTS;
  const settleMs = 1200;
  const liveCache = options.liveCache === true ? new Map() : null;
  const fastShareShell = !/^https?:/i.test(url) && options.checkShareShellHeader !== true;
  const localTarget = !isUrl(url);
  const loadPlan = planViewportLoads(viewports, { isLocal: localTarget, enabled: fastViewportSwitchEnabled() });
  let documentHtml = null;
  // 每视口会话状态。热切换复用同一 page 时，事件处理器在触发时刻读取当前
  // session，保证 console/网络证据仍然按视口归属。
  let session = { liveRequests: [], liveReads: [], viewport: viewports[0] };
  let page = null;
  const viewportName = () => session.viewport.name;
  try {
    for (let index = 0; index < viewports.length; index += 1) {
      const viewport = viewports[index];
      const step = loadPlan[index] || { mode: 'cold' };
      const hotSwitch = step.mode === 'hot' && page;
      if (hotSwitch) {
        // 热切换复用同一已加载 page，不会重新触发首屏 live 请求；继承同一 page
        // 冷加载时已观测并校验的 liveRequests（保留成功与失败证据，绝不放水）。
        const inheritedLiveRequests = (session.liveRequests || []).map(entry => ({
          ...entry,
          reused_from_viewport: entry.reused_from_viewport || session.viewport?.name || null,
        }));
        session = {
          liveRequests: inheritedLiveRequests,
          liveReads: [],
          viewport,
          documentSha256: session.documentSha256 ?? null,
          documentStatus: session.documentStatus ?? null,
        };
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        // 触发页面自身的响应式布局（媒体查询处理器 / ECharts resize）。
        await page.evaluate(() => window.dispatchEvent(new Event('resize')));
        await page.waitForTimeout(settleMs);
      } else {
        if (page) { await page.close().catch(() => {}); }
        session = { liveRequests: [], liveReads: [], viewport };
        page = await browser.newPage({ ...(managedPolicy ? {serviceWorkers:"block"} : {}), viewport: { width: viewport.width, height: viewport.height } });
        if (managedPolicy || liveCache) await page.context().route('**/*', async route=>{
          const req=route.request(), check=requestBinding(managedPolicy,req.url(),req.method(),req.postData());
          if(check?.denied){session.liveRequests.push(check);return route.abort('blockedbyclient');}
          if (liveCache) {
            const action=liveAction(req.url());
            const cached=action?liveCache.get(liveCacheKey(req)):null;
            if (cached) {
              const entry={...(check||{}),action,http:200,business_ok:false,output_count:0,cached_from_viewport:cached.fromViewport};
              session.liveRequests.push(entry);
              session.liveReads.push(Promise.resolve().then(()=>Object.assign(entry,liveResponse(action,200,cached.body))).catch(()=>{}));
              return route.fulfill({status:200, contentType:cached.contentType, body:cached.body});
            }
          }
          return route.continue();
        });
        page.on('pageerror',error=>consoleErrors.push({viewport:viewportName(),type:'error',text:sanitizeBrowserText(error.message)}));
        page.on('console', msg => {
          if (!['error', 'warning'].includes(msg.type())) return;
          const text = msg.text();
          if (!CORE_ERROR_RE.test(text)) return;
          const entry = { viewport: viewportName(), type: msg.type(), text: sanitizeBrowserText(text) };
          if (TRACKER_NOISE_RE.test(text)) nonCoreWarnings.push(entry);
          else consoleErrors.push(entry);
        });
        page.on('requestfailed', request => {
          if (request.resourceType() === 'image') {
            imageNetworkErrors.push({ viewport: viewportName(), type: 'requestfailed', url: sanitizeBrowserText(request.url()), message: sanitizeBrowserText(request.failure()?.errorText || '') });
          }
        });
        page.on('response', response => {
          if (/^https:\/\/(?:www|test)\.quantbuddy\.cn\/embed\/live-page-header\?/i.test(response.url())) {
            headerResponses.push(response.status());
          }
          const action=liveAction(response.url());
          if (action && response.request().method()!=='OPTIONS') {
            const req=response.request();
            const cacheKey=liveCache?liveCacheKey(req):null;
            if (cacheKey && liveCache.has(cacheKey)) return; // replayed entry already recorded at route time
            const binding=requestBinding(managedPolicy,response.url(),req.method(),req.postData());
            const entry={...binding,action,http:response.status(),business_ok:false,output_count:0};
            session.liveRequests.push(entry);
            session.liveReads.push(response.text().then(body=>{
              Object.assign(entry,liveResponse(action,response.status(),body));
              // Cache only a genuine 200 with proven business success from the
              // first viewport; failed responses must always hit the network again.
              if (cacheKey && response.status()===200 && entry.business_ok===true && !liveCache.has(cacheKey)) {
                liveCache.set(cacheKey,{body, contentType:response.headers()['content-type']||'application/json', fromViewport:viewportName()});
              }
            }).catch(()=>{}));
          }
          if (response.request().resourceType() === 'image' && !response.ok()) {
            imageNetworkErrors.push({ viewport: viewportName(), type: `http_${response.status()}`, url: sanitizeBrowserText(response.url()) });
          }
        });
        const navigation = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 });
        let documentSha256 = null;
        let documentStatus = null;
        if (/^https?:/i.test(url) && navigation) {
          documentStatus = navigation.status();
          try { documentSha256 = crypto.createHash('sha256').update(await navigation.body()).digest('hex'); } catch (_) {}
        }
        session.documentSha256 = documentSha256;
        session.documentStatus = documentStatus;
        try {
          await page.waitForFunction(
            () => !window.QB_DATA_RUNTIME || Number(window.QB_DATA_RUNTIME.pending || 0) === 0,
            null,
            { timeout: 30000 },
          );
        } catch (error) {
          consoleErrors.push({ viewport: viewportName(), type: 'error', text: 'QB_DATA_RUNTIME pending 等待超时（30s）' });
        }
        const hasRuntime = await page.evaluate(() => !!window.QB_DATA_RUNTIME);
        // pending=0 只表示取数内核当前没有请求，不代表其它宿主 runtime 已完成最后一次 DOM/ECharts 接管。
        // 始终保留一个稳定窗口，防止“图先出现，宿主 Grant 后完成又清空图表”被瞬时采样放过。
        await page.waitForTimeout(hasRuntime ? settleMs : Math.max(settleMs, 3000));
      }
      // Wait for the observed-request parsing before the next viewport, so the
      // replay cache is populated deterministically and reports carry the real
      // business_ok verdict instead of a pre-parse placeholder.
      if (options.requireLiveData || liveCache) await Promise.race([Promise.allSettled(session.liveReads),delay(3000)]);
      const shareShellHeader = await page.evaluate(shareShellHeaderChecksExpression, fastShareShell);
      const headerResponseStatus = headerResponses.find(status => status >= 200 && status < 400) || headerResponses.at(-1) || 0;
      shareShellHeader.iframe.httpStatus = headerResponseStatus;
      const presentation = await page.evaluate(inspectChartPresentation);
      const imageMetrics = await page.evaluate(prepareImagesExpression);
      const shareModalMetrics = options.checkShareModal ? await page.evaluate(shareModalChecksExpression) : null;
      const metrics = await page.evaluate(pageMetricsExpression);
      metrics.data_labels = await labelChecks.readDataLabels(fn => page.evaluate(fn));
      metrics.pageTitle = await page.evaluate(pageTitleMetrics);
      metrics.assetInfo = await page.evaluate(assetInfoSelectionMetrics);
      metrics.dashboardDesign = await page.evaluate(dashboardDesignMetrics, options.dashboardDesignOptions);
      metrics.images = imageMetrics;
      metrics.presentation = presentation;
      metrics.shareModal = shareModalMetrics;
      metrics.shareShellHeader = shareShellHeader;
      if (options.captureHtml && documentHtml === null) {
        try { documentHtml = await page.evaluate(() => document.documentElement.outerHTML); } catch (_) {}
      }
      results.push({ ...viewportResult(viewport, metrics, options),
                     liveRequests: session.liveRequests,
                     document_sha256: session.documentSha256 ?? null,
                     document_status: session.documentStatus ?? null });
    }
  } finally {
    if (page) { await page.close().catch(() => {}); }
    await browser.close();
  }
  const out = { checked: true, engine: 'playwright', viewports: results, consoleErrors, nonCoreWarnings, imageNetworkErrors };
  if (documentHtml !== null) Object.defineProperty(out, 'documentHtml', { value: documentHtml, enumerable: false });
  return out;
}

function pageMetricsExpression() {
  const doc = document.documentElement;
  const bodyText = document.body ? document.body.innerText : '';
  const h1 = document.querySelector('h1');
  const visibleText = bodyText.replace(/\s+/g, '');
  const placeholderHits = ['QB_SHARED_', 'replace_with_signature', 'pkg_replace', '__PLACEHOLDER__']
    .filter(token => document.documentElement.innerHTML.includes(token));
  const placeholderOnly = visibleText.length > 0 && /^[—\-\s.0暂无数据等待取数加载中]+$/.test(visibleText);
  const runtime = window.QB_DATA_RUNTIME && typeof window.QB_DATA_RUNTIME === 'object'
    ? {
        pending: Number(window.QB_DATA_RUNTIME.pending || 0),
        status: String(window.QB_DATA_RUNTIME.status || ''),
        transport: String(window.QB_DATA_RUNTIME.transport || ''),
        error: window.QB_DATA_RUNTIME.error ? String(window.QB_DATA_RUNTIME.error) : null,
      }
    : null;
  const failureTextHits = ['未返回可绘制数据', '取数失败', '渲染失败', 'CSV 下载失败', 'CSV 解析失败']
    .filter(token => bodyText.includes(token));
  const loadingTextHits = ['取数中', '数据加载中', '加载中…', '加载中...']
    .filter(token => bodyText.includes(token));
  const viewport = { width: window.innerWidth, height: window.innerHeight };
  const coverSelectors = [
    '[data-qb-live-card]',
    '#essenceCard',
    '[data-qb-cover-card]',
    '[data-cover-card]',
    '[data-qb-essence-card]',
    'article[class*="essence"]',
    'article[class*="cover"]',
    'article[class*="card"]',
  ];

  function elementLabel(el, source) {
    if (!el) return '';
    const id = el.id ? `#${el.id}` : '';
    const className = typeof el.className === 'string'
      ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 3).map(name => `.${name}`).join('')
      : '';
    return source || `${el.tagName.toLowerCase()}${id}${className}`;
  }

  function rectInfo(el) {
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    return {
      x: Number(rect.x.toFixed(2)),
      y: Number(rect.y.toFixed(2)),
      width: Number(rect.width.toFixed(2)),
      height: Number(rect.height.toFixed(2)),
      right: Number(rect.right.toFixed(2)),
      bottom: Number(rect.bottom.toFixed(2)),
    };
  }

  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none'
      && style.visibility !== 'hidden'
      && Number(style.opacity || 1) !== 0
      && rect.width > 1
      && rect.height > 1;
  }

  const visibleFontSamples = Array.from(document.body?.querySelectorAll('*') || [])
    .filter(el => !['SCRIPT', 'STYLE', 'NOSCRIPT', 'SVG', 'PATH'].includes(el.tagName))
    .filter(isVisible)
    .filter(el => Array.from(el.childNodes || []).some(node => node.nodeType === Node.TEXT_NODE && String(node.textContent || '').trim()))
    .map(el => ({
      size: Number.parseFloat(getComputedStyle(el).fontSize || '0') || 0,
      label: elementLabel(el, ''),
      text: String(el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 80),
    }))
    .filter(item => item.size > 0)
    .sort((a, b) => a.size - b.size);

  function parseCssColor(value) {
    const text = String(value || '').trim();
    const match = text.match(/rgba?\(([^)]+)\)/i);
    if (!match) return null;
    const parts = match[1].split(',').map(part => Number.parseFloat(part.trim()));
    if (parts.length < 3 || parts.slice(0, 3).some(part => Number.isNaN(part))) return null;
    return {
      r: Math.max(0, Math.min(255, parts[0])),
      g: Math.max(0, Math.min(255, parts[1])),
      b: Math.max(0, Math.min(255, parts[2])),
      a: parts.length >= 4 && !Number.isNaN(parts[3]) ? parts[3] : 1,
      raw: text,
    };
  }

  function colorLuma(color) {
    if (!color) return null;
    return Number((0.2126 * color.r + 0.7152 * color.g + 0.0722 * color.b).toFixed(2));
  }

  function effectiveBackgroundInfo(el) {
    let node = el;
    while (node && node.nodeType === 1) {
      const color = parseCssColor(window.getComputedStyle(node).backgroundColor);
      if (color && color.a >= 0.5) {
        return { color: color.raw, luma: colorLuma(color), selector: elementLabel(node, '') };
      }
      node = node.parentElement;
    }
    return { color: 'rgb(255, 255, 255)', luma: 255, selector: 'default-white' };
  }

  function fontInfo(el) {
    if (!el) return null;
    const style = window.getComputedStyle(el);
    return {
      size: Number.parseFloat(style.fontSize || '0') || 0,
      weight: style.fontWeight || '',
      text: (el.textContent || '').trim(),
    };
  }

  function darkAreaRatio(root, rootRect) {
    if (!root || !rootRect || !rootRect.width || !rootRect.height) return 0;
    const rootArea = rootRect.width * rootRect.height;
    let darkArea = 0;
    const nodes = [root, ...Array.from(root.querySelectorAll('*'))];
    for (const node of nodes) {
      if (!isVisible(node)) continue;
      const rect = node.getBoundingClientRect();
      const area = Math.max(0, rect.width) * Math.max(0, rect.height);
      if (area < 80) continue;
      const color = parseCssColor(window.getComputedStyle(node).backgroundColor);
      const luma = colorLuma(color);
      if (color && color.a >= 0.5 && luma != null && luma < 115) {
        darkArea += Math.min(area, rootArea);
      }
    }
    return Number(Math.min(1, darkArea / rootArea).toFixed(3));
  }

  let coverRoot = null;
  let coverSource = '';
  for (const selector of coverSelectors) {
    const found = document.querySelector(selector);
    if (found) {
      coverRoot = found;
      coverSource = selector;
      break;
    }
  }

  if (!coverRoot) {
    const candidates = Array.from(document.querySelectorAll(
      '[data-qb-cover-card], [data-cover-card], [data-qb-essence-card], article, main > section, main, [class*="essence"], [class*="cover"], [class*="card"]'
    ))
      .filter(isVisible)
      .map(el => {
        const rect = el.getBoundingClientRect();
        const area = rect.width * rect.height;
        const offsetPenalty = Math.abs(rect.left) + Math.abs(rect.top)
          + Math.abs(window.innerWidth - rect.right) + Math.abs(window.innerHeight - rect.bottom);
        return { el, score: area - offsetPenalty * 50 };
      })
      .sort((a, b) => b.score - a.score);
    if (candidates.length) {
      coverRoot = candidates[0].el;
      coverSource = elementLabel(coverRoot, '');
    }
  }

  const coverRect = rectInfo(coverRoot);
  const coverText = coverRoot && coverRoot.innerText ? coverRoot.innerText : '';
  const brandEl = coverRoot ? coverRoot.querySelector('[data-qb-live-card-brand]') : null;
  const dateEl = coverRoot ? coverRoot.querySelector('[data-qb-live-card-date]') : null;
  const titleEl = coverRoot ? coverRoot.querySelector('[data-qb-live-card-title]') : null;
  const descriptionEl = coverRoot ? coverRoot.querySelector('[data-qb-live-card-description]') : null;
  const coreEl = coverRoot ? coverRoot.querySelector('[data-qb-live-card-core]') : null;
  function visibleElements(selector) {
    if (!coverRoot) return [];
    return Array.from(coverRoot.querySelectorAll(selector)).filter(isVisible);
  }
  function textSize(el) {
    return el && el.innerText ? el.innerText.replace(/\s+/g, '').length : 0;
  }
  const infoChipCount = visibleElements([
    '[data-qb-live-card-chip]',
    '.qb-cover-pill',
    '.essence-kpi',
    '.live-card-metric'
  ].join(',')).length;
  const tagCount = visibleElements([
    '[data-qb-live-card-tag]',
    '.live-card-tag',
    '.essence-read > span',
    '.qb-cover-live'
  ].join(',')).length;
  const secondaryBlockCount = visibleElements([
    '.qb-cover-grid',
    '.qb-cover-footer',
    '.essence-summary',
    '.essence-points',
    '.live-card-rank',
    '.live-card-points'
  ].join(',')).length;
  const largeValueCount = visibleElements([
    '.qb-cover-temp .value',
    '.essence-score-value',
    '.live-card-primary-value',
    '[data-qb-live-card-primary-value]'
  ].join(',')).filter(el => {
    const fontSize = Number.parseFloat(getComputedStyle(el).fontSize || '0');
    return fontSize >= 34 && /[\d一二三四五六七八九十优良中差高低冷热]/.test(el.textContent || '');
  }).length;
  const graphicSelector = '[data-qb-live-card-visual], .qb-cover-bars, .live-card-snow, canvas, svg';
  const graphicCount = visibleElements(graphicSelector).filter(el => {
    const ancestor = el.parentElement && el.parentElement.closest(graphicSelector);
    if (ancestor && coverRoot.contains(ancestor)) return false;
    const rect = el.getBoundingClientRect();
    return rect.width >= 40 && rect.height >= 30;
  }).length;
  const coverPlaceholderHits = ['取数中', '判断生成中', '读取中', '加载中', '数据加载中', '等待取数', '暂无数据']
    .filter(token => coverText.includes(token));
  const dashCount = (coverText.match(/—/g) || []).length;
  const rootRatio = coverRect && coverRect.height > 0 ? coverRect.width / coverRect.height : 0;
  const tolerance = 3;
  const sizeTolerance = 6;
  const coverFillsViewport = !!coverRect
    && Math.abs(coverRect.x) <= tolerance
    && Math.abs(coverRect.y) <= tolerance
    && coverRect.width >= viewport.width - sizeTolerance
    && coverRect.height >= viewport.height - sizeTolerance
    && coverRect.right <= viewport.width + sizeTolerance
    && coverRect.bottom <= viewport.height + sizeTolerance;
  const coverRatioOk = !!coverRect && Math.abs(rootRatio - (4 / 3)) <= 0.035;
  const rootBackground = effectiveBackgroundInfo(coverRoot);
  const bodyBackground = effectiveBackgroundInfo(document.body || document.documentElement);
  const darkCoverage = darkAreaRatio(coverRoot, coverRect);

  function stockComparisonMetrics() {
    const cfgNode = document.querySelector('script[data-qbv-stock-instance]');
    if (!cfgNode) return null;
    try {
      const config = JSON.parse(cfgNode.textContent || '{}');
      const benchmarkSource = config?.data_sources?.benchmark_series || config?.comparison?.benchmark_series;
      if (!config || config.version !== 'stock_analysis_instance_v1' || !benchmarkSource) return null;
      const assetName = String(config.asset?.name || '').trim();
      const benchmarkName = String(config.comparison?.name || config.comparison?.benchmark?.name || '沪深300').trim();
      const expectedSeries = [assetName ? `${assetName}收盘价` : '收盘价', benchmarkName].filter(Boolean);
      const expectedSeriesAliases = [
        Array.from(new Set([expectedSeries[0], '收盘价'].filter(Boolean))),
        [benchmarkName],
      ];
      const chartEl = document.getElementById('priceChart');
      const canvasCount = chartEl ? chartEl.querySelectorAll('canvas').length : 0;
      const chart = chartEl && window.echarts && typeof window.echarts.getInstanceByDom === 'function'
        ? window.echarts.getInstanceByDom(chartEl)
        : null;
      const option = chart && typeof chart.getOption === 'function' ? chart.getOption() : null;
      const optionSeries = Array.isArray(option?.series) ? option.series : [];
      const hasDatum = value => {
        if (Array.isArray(value)) return value.length > 1 ? value[1] != null : value.some(item => item != null);
        return value != null;
      };
      const series = optionSeries.map(item => ({
        name: String(item?.name || ''),
        yAxisIndex: Number.isFinite(Number(item?.yAxisIndex)) ? Number(item.yAxisIndex) : 0,
        pointCount: Array.isArray(item?.data) ? item.data.filter(hasDatum).length : 0,
      }));
      const optionSeriesForAliases = aliases => optionSeries.find(item => aliases.includes(String(item?.name || '')));
      const primaryOption = optionSeriesForAliases(expectedSeriesAliases[0] || []);
      const benchmarkOption = optionSeriesForAliases(expectedSeriesAliases[1] || []);
      const primaryData = Array.isArray(primaryOption?.data) ? primaryOption.data : [];
      const benchmarkData = Array.isArray(benchmarkOption?.data) ? benchmarkOption.data : [];
      const alignedLength = Math.max(primaryData.length, benchmarkData.length);
      let overlapPointCount = 0;
      let latestCommonIndex = -1;
      let latestEitherIndex = -1;
      for (let index = 0; index < alignedLength; index += 1) {
        const primaryValid = hasDatum(primaryData[index]);
        const benchmarkValid = hasDatum(benchmarkData[index]);
        if (primaryValid || benchmarkValid) latestEitherIndex = index;
        if (primaryValid && benchmarkValid) {
          overlapPointCount += 1;
          latestCommonIndex = index;
        }
      }
      const latestCommonLag = latestEitherIndex >= 0 && latestCommonIndex >= 0
        ? latestEitherIndex - latestCommonIndex
        : null;
      const yAxes = Array.isArray(option?.yAxis) ? option.yAxis.map(axis => ({
        name: String(axis?.name || ''),
        position: String(axis?.position || ''),
      })) : [];
      const tableHeaders = Array.from(document.querySelectorAll('#priceTable th'))
        .map(item => (item.textContent || '').trim())
        .filter(Boolean);
      return { required: true, expectedSeries, expectedSeriesAliases, tableHeaders, chartPresent: !!chart, canvasCount, series, yAxes, overlapPointCount, latestCommonLag };
    } catch (error) {
      return { required: true, error: String(error && error.message ? error.message : error) };
    }
  }

  function liveValueMetrics() {
    const roots = new Set(document.querySelectorAll('[data-qb-live-mode="live"]'));
    // Legacy pages may not carry the div-level marker. Only an explicit visible
    // LIVE badge opts a semantic module into this check; ordinary text mentions do not.
    for (const badge of document.querySelectorAll('span,div,strong,em')) {
      const text = String(badge.textContent || '').trim().replace(/\s+/g, ' ');
      if (!/^(?:●\s*)?LIVE$/i.test(text) || !isVisible(badge)) continue;
      const root = badge.closest('[data-qb-live-mode],section,article,aside,[class*="card"],[class*="module"]');
      if (root && root !== document.body) roots.add(root);
    }

    const emptyValues = [];
    for (const root of roots) {
      if (!isVisible(root)) continue;
      for (const node of root.querySelectorAll('*')) {
        // SVG tagName is lower-case in browsers; geometry has no text by design.
        if (node.namespaceURI === 'http://www.w3.org/2000/svg' || ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(node.tagName)) continue;
        if (!isVisible(node) || node.children.length) continue;
        const raw = String(node.textContent || '').replace(/\u00a0/g, ' ').trim();
        // Replaced media and CSS-painted geometry render without text. They
        // are not data slots. Keep empty semantic value cells under the gate,
        // even if their container has a background; placeholders still fail.
        if (raw === '') {
          if (['CANVAS', 'IMG', 'VIDEO', 'AUDIO', 'HR', 'BR', 'WBR'].includes(node.tagName)) continue;
          const valueSlot = node.matches('td,th,dd,output,[data-qb-value],[data-qb-live-value],[data-value],[data-field],[role="cell"],[role="gridcell"],[role="status"]')
            || /(?:^|[-_\s])(?:val|value|metric|price|amount|number|datum|kpi)(?:$|[-_\s])/i.test(`${node.id} ${node.className}`.replace(/([a-z0-9])([A-Z])/g, '$1 $2'));
          const style = getComputedStyle(node);
          const painted = style.backgroundImage !== 'none'
            || !['transparent', 'rgba(0, 0, 0, 0)'].includes(style.backgroundColor);
          if (!valueSlot && painted) continue;
        }
        const empty = raw === ''
          || /^(?:--?|—+|nan)(?:\s*(?:%|％|元|万亿|亿|万|股|手|倍|次))?$/i.test(raw);
        if (empty) {
          emptyValues.push({ selector: elementLabel(node, ''), value: raw });
        }
      }
    }
    return { modules: roots.size, emptyValues };
  }

  // hybrid-v1 空表硬拦截：主榜/透视表有 thead 表头但 tbody 无任何数据行时
  // 记 problem（EMPTY_TABLE_BODY）。线上案例：RankedScreenerTable 只绑
  // dataSource 未写 props.rows，SSR 与运行时双双渲染空 <tbody>，旧验收放行。
  function emptyTableMetrics() {
    const items = [];
    const seen = new Set();
    const scan = selector => {
      for (const table of document.querySelectorAll(selector)) {
        if (seen.has(table)) continue;
        seen.add(table);
        if (!isVisible(table)) continue;
        const hasHead = !!table.querySelector('thead th');
        const bodyRows = table.querySelectorAll('tbody tr').length;
        if (hasHead && bodyRows === 0) {
          items.push({ selector: elementLabel(table, ''), rows: 0 });
        }
      }
    };
    scan('.qbh-rank-table');
    scan('.qbh-pivot-table');
    scan('table[data-qb-primary-ranking="1"]');
    return { scanned: true, items };
  }

  // [hidden] 失效检测：作者类样式（如 .board-error{display:flex}）优先级高于
  // 浏览器默认的 [hidden]{display:none}，会让 hidden 属性失效（线上翻车案例：
  // 报错条 hidden 却常驻显示）。命中条件：元素带 hidden 属性、跳过非渲染标签、
  // 自身计算样式 display 非 none 且非 visibility:hidden，且真实占宽高或有可见
  // 文本（getClientRects 为空说明祖先链隐藏，此时 innerText 会回退 textContent，
  // 不得据此判可见）。修复方式：shell.css 全局兜底，或作者改用 class 控制显隐。
  function hiddenAttrMetrics() {
    const skipTags = new Set(['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT', 'LINK', 'META', 'BASE', 'SLOT', 'INPUT', 'DATALIST']);
    const items = [];
    for (const el of document.querySelectorAll('[hidden]')) {
      if (skipTags.has(el.tagName)) continue;
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      const rect = el.getBoundingClientRect();
      const rendered = el.getClientRects().length > 0;
      const hasText = rendered && String(el.innerText || '').replace(/\s+/g, '').length > 0;
      const occupies = rect.width > 1 && rect.height > 1;
      if (!occupies && !hasText) continue;
      items.push({
        selector: elementLabel(el, ''),
        display: style.display,
        text: String(el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60),
        rect: { width: Number(rect.width.toFixed(1)), height: Number(rect.height.toFixed(1)) },
      });
    }
    return { scanned: true, items };
  }

  // 桌面端“向内挤压”布局软告警：横向溢出检查抓不到的塌缩形态（线上案例：
  // 平台 foundation 注入 12 列 .qb-grid 与作者自拟 .qb-grid 撞名半覆盖，
  // 6 张卡片被挤成 89px 宽、1 万像素高的竖条，右侧空 6 列）。这里只采集
  // 证据供 summarize 追加到 warnings，绝不写入 problems，不阻断上线。
  function layoutSqueezeMetrics() {
    const items = [];
    // 按 kind 限流，避免大页面把告警刷爆；GRID_EMPTY_TRACKS 最具诊断价值，单独保额。
    const KIND_LIMITS = { MODULE_TOO_NARROW: 6, CHART_TOO_NARROW: 6, GRID_EMPTY_TRACKS: 4 };
    const counts = { MODULE_TOO_NARROW: 0, CHART_TOO_NARROW: 0, GRID_EMPTY_TRACKS: 0 };
    const push = item => {
      if (counts[item.kind] >= (KIND_LIMITS[item.kind] || 6)) return;
      counts[item.kind] += 1;
      items.push(item);
    };
    const rounded = value => Number(value.toFixed(1));
    const richContent = el => {
      if (el.querySelector('table')) return true;
      if (el.matches('[data-qb-chart],canvas,svg') || el.querySelector('[data-qb-chart],canvas,svg')) return true;
      return String(el.innerText || '').replace(/\s+/g, '').length >= 80;
    };
    const squeezedRect = rect => rect.width < 180
      || (rect.width > 0 && rect.height > 1500 && rect.height / rect.width > 15);
    if (window.innerWidth <= 680) return items; // 仅桌面视口检测

    // 收集检测对象：可见 [data-qb-module] + 多子项 grid 容器的直接子元素。
    const candidates = new Set();
    const gridContainers = [];
    for (const el of document.querySelectorAll('[data-qb-module]')) {
      if (isVisible(el)) candidates.add(el);
    }
    for (const el of document.querySelectorAll('body *')) {
      if (!isVisible(el) || !/^(inline-)?grid$/.test(getComputedStyle(el).display)) continue;
      const children = Array.from(el.children).filter(isVisible);
      if (children.length < 2) continue;
      gridContainers.push({ container: el, children, rect: el.getBoundingClientRect() });
      for (const child of children) candidates.add(child);
    }

    // 1) 模块 / 网格子项过窄：内容有表格、图表或长文本，却被挤到 <180px，
    //    或塌缩成高度 >1500 且高宽比 >15 的竖条。
    for (const el of candidates) {
      const rect = el.getBoundingClientRect();
      if (!richContent(el) || !squeezedRect(rect)) continue;
      push({
        kind: 'MODULE_TOO_NARROW',
        selector: elementLabel(el, ''),
        width: rounded(rect.width),
        height: rounded(rect.height),
      });
    }

    // 2) 图表容器过窄：可见 [data-qb-chart] 桌面实测宽 <200px（图表渲染不出可读内容）。
    for (const el of document.querySelectorAll('[data-qb-chart]')) {
      if (!isVisible(el)) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width >= 200) continue;
      push({
        kind: 'CHART_TOO_NARROW',
        selector: elementLabel(el, ''),
        width: rounded(rect.width),
        height: rounded(rect.height),
      });
    }

    // 3) 网格右侧大面积空轨：宽 ≥600px 的多子项 grid，可见子项横向并集覆盖
    //    不足容器宽 60% 且存在 <180px 子项（撞名 12 列网格的典型形态）。
    for (const { container, children, rect } of gridContainers) {
      if (rect.width < 600) continue;
      const childRects = children.map(child => child.getBoundingClientRect());
      if (!childRects.some(childRect => childRect.width < 180)) continue;
      const intervals = childRects
        .map(childRect => [childRect.left, childRect.right])
        .sort((a, b) => a[0] - b[0]);
      let union = 0;
      let start = -Infinity;
      let end = -Infinity;
      for (const [left, right] of intervals) {
        if (left > end) {
          if (end > -Infinity) union += end - start;
          start = left;
          end = right;
        } else {
          end = Math.max(end, right);
        }
      }
      if (end > -Infinity) union += end - start;
      const coverage = rect.width > 0 ? union / rect.width : 1;
      if (coverage >= 0.6) continue;
      push({
        kind: 'GRID_EMPTY_TRACKS',
        selector: elementLabel(container, ''),
        width: rounded(rect.width),
        height: rounded(rect.height),
        coverage_pct: Math.round(coverage * 100),
      });
    }
    return items;
  }

  // P0（2026-12-30）hybrid-v1 两级布局 IR 几何美学硬门禁（桌面视口、确定性）：
  // 1) LAYOUT_ROW_HEIGHT_IMBALANCE：同一 .qbh-band 内并排 .qbh-slot 的真实内容
  //    高度比 R_h = max(H)/min(H) > 1.65 且绝对差 > 260px（切忌读被 grid
  //    align-items:stretch 拉平的外壳高度——这里取槽内可见子块 top/bottom 并集）；
  // 2) LAYOUT_BAND_DEAD_SPACE：宽 ≥768px 的多列带，Band 外接矩形面积扣除内部
  //    可见组件真实面积与规范网格间距面积后，死白占比 V_dead > 0.20。
  // 仅对 hybrid-v1（[data-qb-hybrid-root]）且含 .qbh-band 的页面生效，
  // 非 hybrid 静态页与单列/full 带天然豁免，避免误报。
  function layoutBandMetrics() {
    const items = [];
    if (window.innerWidth <= 680) return items; // 仅桌面视口检测
    if (!document.querySelector('[data-qb-hybrid-root]')) return items;
    const rounded = value => Number(value.toFixed(1));
    // 槽内真实内容外接盒：所有可见后代元素 rect 的并集（排除被拉伸的空外壳）。
    const contentBox = slot => {
      let top = Infinity, bottom = -Infinity, left = Infinity, right = -Infinity, found = false;
      for (const el of slot.querySelectorAll('*')) {
        if (!isVisible(el)) continue;
        const rect = el.getBoundingClientRect();
        top = Math.min(top, rect.top);
        bottom = Math.max(bottom, rect.bottom);
        left = Math.min(left, rect.left);
        right = Math.max(right, rect.right);
        found = true;
      }
      if (!found) return null;
      return { top, bottom, left, right, width: right - left, height: bottom - top };
    };
    for (const band of document.querySelectorAll('.qbh-band')) {
      if (!isVisible(band)) continue;
      const slots = Array.from(band.children).filter(el => el.classList.contains('qbh-slot') && isVisible(el));
      if (slots.length < 2) continue; // 单列/full 带豁免
      const slotRects = slots.map(slot => slot.getBoundingClientRect());
      // 并排判定：同一网格行（外壳 top 对齐 ±2px）且水平相邻不重叠。
      const sameRow = slotRects.every(rect => Math.abs(rect.top - slotRects[0].top) <= 2);
      if (!sameRow) continue;
      const boxes = slots.map(contentBox);
      if (boxes.some(box => !box || box.height <= 0)) continue;
      const heights = boxes.map(box => box.height);
      const maxH = Math.max(...heights);
      const minH = Math.min(...heights);
      const ratio = minH > 0 ? maxH / minH : Infinity;
      if (ratio > 1.65 && maxH - minH > 260) {
        items.push({
          kind: 'ROW_HEIGHT_IMBALANCE',
          selector: elementLabel(band, ''),
          ratio: Number(ratio.toFixed(2)),
          maxHeight: rounded(maxH),
          minHeight: rounded(minH),
          diff: rounded(maxH - minH),
        });
      }
      const bandRect = band.getBoundingClientRect();
      if (bandRect.width < 768 || bandRect.height <= 0) continue;
      const gap = Number.parseFloat(getComputedStyle(band).columnGap) || 12;
      const bandArea = bandRect.width * bandRect.height;
      const contentArea = boxes.reduce((sum, box) => sum + Math.max(0, box.width) * Math.max(0, box.height), 0);
      const gapArea = (slots.length - 1) * gap * bandRect.height;
      const dead = (bandArea - contentArea - gapArea) / bandArea;
      if (dead > 0.20) {
        items.push({
          kind: 'BAND_DEAD_SPACE',
          selector: elementLabel(band, ''),
          deadPct: Math.round(dead * 100),
          width: rounded(bandRect.width),
          height: rounded(bandRect.height),
        });
      }
    }
    return items;
  }

  const stockComparison = stockComparisonMetrics();
  return {
    hiddenAttr: hiddenAttrMetrics(),
    emptyTables: emptyTableMetrics(),
    layoutSqueezeWarnings: layoutSqueezeMetrics(),
    layoutBandProblems: layoutBandMetrics(),
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    scrollHeight: doc.scrollHeight,
    clientHeight: doc.clientHeight,
    hasH1: !!(h1 && h1.textContent.trim()),
    placeholderHits,
    placeholderOnly,
    runtime,
    failureTextHits,
    loadingTextHits,
    stockComparison,
    liveValues: liveValueMetrics(),
    visibleFonts: {
      minimumPx: visibleFontSamples.length ? visibleFontSamples[0].size : null,
      smallest: visibleFontSamples.slice(0, 8),
    },
    shareModal: null,
    cover: {
      rootFound: !!coverRoot,
      selector: elementLabel(coverRoot, coverSource),
      visible: isVisible(coverRoot),
      rect: coverRect,
      fillsViewport: coverFillsViewport,
      ratio: Number(rootRatio.toFixed(4)),
      ratioOk: coverRatioOk,
      placeholderHits: coverPlaceholderHits,
      dashCount,
      textLength: coverText.replace(/\s+/g, '').length,
      contentBudget: {
        titleLength: textSize(titleEl),
        descriptionLength: textSize(descriptionEl),
        infoChipCount,
        tagCount,
        secondaryBlockCount,
        largeValueCount,
        graphicCount,
      },
      rootHasLiveCardMarker: !!(coverRoot && coverRoot.hasAttribute('data-qb-live-card')),
      containsLegacyVisibleName: coverText.includes('精华卡'),
      background: {
        root: rootBackground,
        body: bodyBackground,
        darkAreaRatio: darkCoverage,
      },
      contract: {
        brand: fontInfo(brandEl),
        date: fontInfo(dateEl),
        title: fontInfo(titleEl),
        description: fontInfo(descriptionEl),
        coreFound: !!coreEl && isVisible(coreEl),
        dateLooksIso: !!(dateEl && /^\d{4}-\d{2}-\d{2}$/.test((dateEl.textContent || '').trim())),
      },
    },
  };
}

function viewportResult(viewport, metrics, options = {}) {
  const result = {
    viewport: viewport.name,
    width: viewport.width,
    horizontalOverflow: metrics.scrollWidth > metrics.clientWidth + 2,
    verticalOverflow: metrics.scrollHeight > metrics.clientHeight + 2,
    hasH1: metrics.hasH1,
    pageTitle: metrics.pageTitle || null,
    assetInfo: metrics.assetInfo || null,
    data_labels: metrics.data_labels || null,
    presentation: metrics.presentation || null,
    placeholderHits: metrics.placeholderHits,
    placeholderOnly: metrics.placeholderOnly,
    runtime: metrics.runtime,
    failureTextHits: metrics.failureTextHits || [],
    loadingTextHits: metrics.loadingTextHits || [],
    hiddenAttr: metrics.hiddenAttr || { scanned: false, items: [] },
    emptyTables: metrics.emptyTables || { scanned: false, items: [] },
    layoutSqueezeWarnings: metrics.layoutSqueezeWarnings || [],
    layoutBandProblems: metrics.layoutBandProblems || [],
    liveValues: metrics.liveValues || { modules: 0, emptyValues: [] },
    visibleFonts: metrics.visibleFonts || { minimumPx: null, smallest: [] },
    shareModal: metrics.shareModal || null,
    shareShellHeader: metrics.shareShellHeader || null,
    images: {
      ...(metrics.images || {}),
      broken: (metrics.images?.broken || []).map(item => ({ ...item, src: sanitizeBrowserText(item.src) })),
    },
    stockComparison: metrics.stockComparison || null,
    dashboardDesign: metrics.dashboardDesign || null,
  };
  return result;
}

function waitForDebugEndpoint(proc) {
  return new Promise((resolve, reject) => {
    let output = '';
    const timer = setTimeout(() => {
      reject(new Error(`browser did not expose DevTools endpoint: ${output.slice(-500)}`));
    }, 10000);
    const onData = chunk => {
      output += chunk.toString();
      const match = output.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (match) {
        clearTimeout(timer);
        resolve(match[1]);
      }
    };
    proc.stderr.on('data', onData);
    proc.stdout.on('data', onData);
    proc.once('exit', code => {
      clearTimeout(timer);
      reject(new Error(`browser exited before DevTools endpoint was ready: ${code}; ${output.slice(-500)}`));
    });
  });
}

async function fetchJson(url) {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`HTTP ${resp.status} for ${url}`);
  return await resp.json();
}

async function pageWebSocketUrl(debugWs) {
  const port = (debugWs.match(/127\.0\.0\.1:(\d+)/) || debugWs.match(/localhost:(\d+)/) || [])[1];
  if (!port) throw new Error(`cannot parse DevTools port from ${debugWs}`);
  const base = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 20; i += 1) {
    const targets = await fetchJson(`${base}/json/list`).catch(() => []);
    const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
    if (page) return page.webSocketDebuggerUrl;
    await delay(250);
  }
  throw new Error('no DevTools page target found');
}

class CdpSession {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.eventHandlers = new Set();
    ws.onmessage = event => {
      const msg = JSON.parse(event.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result || {});
        return;
      }
      for (const handler of this.eventHandlers) handler(msg);
    };
  }

  send(method, params = {}) {
    const id = this.nextId++;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      setTimeout(() => {
        if (this.pending.delete(id)) reject(new Error(`CDP timeout: ${method}`));
      }, 30000);
    });
  }

  onEvent(handler) {
    this.eventHandlers.add(handler);
    return () => this.eventHandlers.delete(handler);
  }

  waitForEvent(method, timeout = 30000) {
    return new Promise((resolve, reject) => {
      const off = this.onEvent(msg => {
        if (msg.method === method) {
          clearTimeout(timer);
          off();
          resolve(msg.params || {});
        }
      });
      const timer = setTimeout(() => {
        off();
        reject(new Error(`CDP event timeout: ${method}`));
      }, timeout);
    });
  }
}

class MinimalWebSocket {
  constructor(socket) {
    this.socket = socket;
    this.buffer = Buffer.alloc(0);
    this.onmessage = null;
    this.onerror = null;
    socket.on('data', chunk => this.handleData(chunk));
    socket.on('error', err => {
      if (this.onerror) this.onerror(err);
    });
  }

  handleData(chunk) {
    this.buffer = Buffer.concat([this.buffer, chunk]);
    while (this.buffer.length >= 2) {
      const b0 = this.buffer[0];
      const b1 = this.buffer[1];
      const opcode = b0 & 0x0f;
      const masked = (b1 & 0x80) !== 0;
      let len = b1 & 0x7f;
      let offset = 2;
      if (len === 126) {
        if (this.buffer.length < offset + 2) return;
        len = this.buffer.readUInt16BE(offset);
        offset += 2;
      } else if (len === 127) {
        if (this.buffer.length < offset + 8) return;
        len = Number(this.buffer.readBigUInt64BE(offset));
        offset += 8;
      }
      let mask = null;
      if (masked) {
        if (this.buffer.length < offset + 4) return;
        mask = this.buffer.subarray(offset, offset + 4);
        offset += 4;
      }
      if (this.buffer.length < offset + len) return;
      let payload = this.buffer.subarray(offset, offset + len);
      this.buffer = this.buffer.subarray(offset + len);
      if (mask) {
        payload = Buffer.from(payload.map((byte, i) => byte ^ mask[i % 4]));
      }
      if (opcode === 1 && this.onmessage) {
        this.onmessage({ data: payload.toString('utf8') });
      } else if (opcode === 8) {
        this.close();
      } else if (opcode === 9) {
        this.sendFrame(payload, 0x0a);
      }
    }
  }

  send(data) {
    this.sendFrame(Buffer.from(data), 0x01);
  }

  sendFrame(payload, opcode) {
    const mask = crypto.randomBytes(4);
    let header;
    if (payload.length < 126) {
      header = Buffer.from([0x80 | opcode, 0x80 | payload.length]);
    } else if (payload.length <= 0xffff) {
      header = Buffer.alloc(4);
      header[0] = 0x80 | opcode;
      header[1] = 0x80 | 126;
      header.writeUInt16BE(payload.length, 2);
    } else {
      header = Buffer.alloc(10);
      header[0] = 0x80 | opcode;
      header[1] = 0x80 | 127;
      header.writeBigUInt64BE(BigInt(payload.length), 2);
    }
    const masked = Buffer.alloc(payload.length);
    for (let i = 0; i < payload.length; i += 1) {
      masked[i] = payload[i] ^ mask[i % 4];
    }
    this.socket.write(Buffer.concat([header, mask, masked]));
  }

  close() {
    try {
      this.socket.end();
    } catch {}
  }
}

function openRawWebSocket(wsUrl) {
  return new Promise((resolve, reject) => {
    const parsed = new URL(wsUrl);
    const port = Number(parsed.port || 80);
    const host = parsed.hostname;
    const socket = net.createConnection({ host, port });
    const key = crypto.randomBytes(16).toString('base64');
    let buffer = Buffer.alloc(0);
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error(`DevTools websocket handshake timeout: ${wsUrl}`));
    }, 10000);
    socket.once('connect', () => {
      socket.write([
        `GET ${parsed.pathname}${parsed.search} HTTP/1.1`,
        `Host: ${host}:${port}`,
        'Upgrade: websocket',
        'Connection: Upgrade',
        `Sec-WebSocket-Key: ${key}`,
        'Sec-WebSocket-Version: 13',
        '\r\n',
      ].join('\r\n'));
    });
    socket.on('data', chunk => {
      buffer = Buffer.concat([buffer, chunk]);
      const headerEnd = buffer.indexOf('\r\n\r\n');
      if (headerEnd < 0) return;
      const head = buffer.subarray(0, headerEnd).toString('utf8');
      const rest = buffer.subarray(headerEnd + 4);
      if (!/^HTTP\/1\.1 101\b/.test(head)) {
        clearTimeout(timer);
        socket.destroy();
        reject(new Error(`DevTools websocket handshake failed: ${head.split('\r\n')[0]}`));
        return;
      }
      clearTimeout(timer);
      socket.removeAllListeners('data');
      const ws = new MinimalWebSocket(socket);
      if (rest.length) ws.handleData(rest);
      resolve(ws);
    });
    socket.once('error', err => {
      clearTimeout(timer);
      reject(err);
    });
  });
}

async function openWebSocket(url) {
  if (typeof WebSocket !== 'function') return openRawWebSocket(url);
  const ws = new WebSocket(url);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error(`cannot connect DevTools websocket: ${url}`));
  });
  return ws;
}

async function cdpBrowserChecks(url, options = {}) {
  const browserPath = findBrowser();
  if (!browserPath) return { checked: false, skipped: true, reason: 'system Chrome/Edge browser not found' };

  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'qbv-verify-'));
  const browserArgs = [
    '--headless=new',
    '--remote-debugging-port=0',
    `--user-data-dir=${userDataDir}`,
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
  ];
  if (options.relaxSecurity) {
    // fork-local 本地 file://(origin=null) 专用：放开同源策略让真实 package/grant 取数能跑完渲染。
    // 仅限本地 fork-local，不影响 public-smoke 的正常安全策略。
    browserArgs.push('--disable-web-security', '--disable-features=IsolateOrigins,site-per-process');
  }
  browserArgs.push('about:blank');
  const proc = spawn(browserPath, browserArgs, { stdio: ['ignore', 'pipe', 'pipe'] });

  try {
    const debugWs = await waitForDebugEndpoint(proc);
    const ws = await openWebSocket(await pageWebSocketUrl(debugWs));
    const cdp = new CdpSession(ws);
    const results = [];
    const consoleErrors = [];
    const nonCoreWarnings = [];
    const imageNetworkErrors = [];
    let currentViewport = 'unknown';
    let documentHtml = null;
    const headerResponses = [];
    const documentRequests = new Map();
    const documentStatuses = new Map();
    let liveResponses=[], deniedBindings=[];
    const observedBindings=new Map();
    cdp.onEvent(msg => {
      if (managedPolicy && msg.method==='Fetch.requestPaused') {
        const {requestId,request,networkId}=msg.params;
        const check=requestBinding(managedPolicy,request.url,request.method,request.postData);
        if (networkId && check) observedBindings.set(networkId, check);
        if(check?.denied) deniedBindings.push(check);
        cdp.send(check?.denied?'Fetch.failRequest':'Fetch.continueRequest',check?.denied?{requestId,errorReason:'BlockedByClient'}:{requestId}).catch(()=>{});
      }
      if (msg.method === 'Runtime.exceptionThrown') {
        const text = msg.params?.exceptionDetails?.text || 'Runtime exception';
        const entry = { viewport: currentViewport, type: 'error', text: sanitizeBrowserText(text) };
        if (TRACKER_NOISE_RE.test(text)) nonCoreWarnings.push(entry);
        else consoleErrors.push(entry);
      }
      if (msg.method === 'Runtime.consoleAPICalled') {
        const type = msg.params?.type || '';
        const text = (msg.params?.args || []).map(arg => String(arg.value || arg.description || '')).join(' ');
        if (!['error', 'warning', 'warn'].includes(type) || !CORE_ERROR_RE.test(text)) return;
        const entry = { viewport: currentViewport, type, text: sanitizeBrowserText(text) };
        if (TRACKER_NOISE_RE.test(text)) nonCoreWarnings.push(entry);
        else consoleErrors.push(entry);
      }
      if (msg.method === 'Network.loadingFailed' && msg.params?.type === 'Image') {
        imageNetworkErrors.push({ viewport: currentViewport, type: 'requestfailed', message: sanitizeBrowserText(msg.params?.errorText || '') });
      }
      if (msg.method === 'Network.responseReceived' && msg.params?.type === 'Document') {
        documentRequests.set(msg.params.frameId, msg.params.requestId);
        documentStatuses.set(msg.params.frameId, Number(msg.params?.response?.status || 0) || null);
      }
      if (msg.method === 'Network.responseReceived') {
        const responseUrl = String(msg.params?.response?.url || '');
        if (/^https:\/\/(?:www|test)\.quantbuddy\.cn\/embed\/live-page-header\?/i.test(responseUrl)) {
          headerResponses.push(Number(msg.params?.response?.status || 0));
        }
        const action=liveAction(responseUrl);
        if (action && msg.params.type!=='Preflight') liveResponses.push({requestId:msg.params.requestId,action,http:Number(msg.params.response.status)});
      }
      if (msg.method === 'Network.responseReceived' && msg.params?.type === 'Image' && Number(msg.params?.response?.status || 0) >= 400) {
        imageNetworkErrors.push({ viewport: currentViewport, type: `http_${msg.params.response.status}`, url: sanitizeBrowserText(msg.params.response.url || '') });
      }
    });
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Network.enable');
    if (managedPolicy) {
      await cdp.send('Network.setBypassServiceWorker',{bypass:true});
      await cdp.send('Fetch.enable',{patterns:[{urlPattern:'*queryDataGrant*'},{urlPattern:'*queryFormulaPackage*'}]});
    }
    const viewports = VIEWPORTS;
    const settleMs = 1200;
    for (const viewport of viewports) {
      currentViewport = viewport.name;
      await cdp.send('Emulation.setDeviceMetricsOverride', {
        width: viewport.width,
        height: viewport.height,
        deviceScaleFactor: 1,
        mobile: viewport.mobile,
      });
      const loaded = cdp.waitForEvent('Page.loadEventFired', 30000).catch(() => null);
      documentRequests.clear();
      documentStatuses.clear();
      liveResponses=[];deniedBindings=[];observedBindings.clear();
      const navigation = await cdp.send('Page.navigate', { url });
      // Chrome reports DNS/TLS/connection failures here instead of throwing.
      if (navigation && navigation.errorText) throw new Error(`page navigation failed: ${navigation.errorText}`);
      await loaded;
      let documentSha256 = null;
      const documentStatus = /^https?:/i.test(url) ? (documentStatuses.get(navigation.frameId) ?? null) : null;
      const documentRequest = documentRequests.get(navigation.frameId);
      if (/^https?:/i.test(url) && documentRequest) {
        try {
          const response = await cdp.send('Network.getResponseBody', { requestId: documentRequest });
          documentSha256 = crypto.createHash('sha256').update(Buffer.from(response.body, response.base64Encoded ? 'base64' : 'utf8')).digest('hex');
        } catch (_) {}
      }
      const runtimeDeadline = Date.now() + 30000;
      for (;;) {
        const state = await cdp.send('Runtime.evaluate', {
          expression: `!window.QB_DATA_RUNTIME || Number(window.QB_DATA_RUNTIME.pending || 0) === 0`,
          returnByValue: true,
        });
        if (state.result && state.result.value === true) break;
        if (Date.now() >= runtimeDeadline) {
          consoleErrors.push({ viewport: viewport.name, type: 'error', text: 'QB_DATA_RUNTIME pending 等待超时（30s）' });
          break;
        }
        await delay(100);
      }
      const runtimePresent = await cdp.send('Runtime.evaluate', {
        expression: `!!window.QB_DATA_RUNTIME`,
        returnByValue: true,
      });
      // 与 Playwright 路径一致：即使 QB_DATA_RUNTIME 已 ready，也等待宿主异步渲染稳定。
      await delay(runtimePresent.result && runtimePresent.result.value ? settleMs : Math.max(settleMs, 3000));
      const fastShareShellCdp = !/^https?:/i.test(url) && options.checkShareShellHeader !== true;
      const shareShellHeaderResult = await cdp.send('Runtime.evaluate', {expression: `(${shareShellHeaderChecksExpression.toString()})(${JSON.stringify(fastShareShellCdp)})`, returnByValue:true, awaitPromise:true});
      if (shareShellHeaderResult.exceptionDetails) throw new Error('Share Shell header checks failed');
      const shareShellHeader = shareShellHeaderResult.result?.value || {checked:false};
      shareShellHeader.iframe = shareShellHeader.iframe || {};
      shareShellHeader.iframe.httpStatus = headerResponses.find(status => status >= 200 && status < 400) || headerResponses.at(-1) || 0;
      const presentation = await cdp.send('Runtime.evaluate', {expression: `(${inspectChartPresentation.toString()})()`, returnByValue:true, awaitPromise:true});
      const preparedImages = await cdp.send('Runtime.evaluate', {
        expression: `(${prepareImagesExpression.toString()})()`,
        returnByValue: true,
        awaitPromise: true,
      });
      const shareModalMetrics = options.checkShareModal ? await cdp.send('Runtime.evaluate', {
        expression: `(${shareModalChecksExpression.toString()})()`,
        returnByValue: true,
        awaitPromise: true,
      }) : null;
      const evaluated = await cdp.send('Runtime.evaluate', {
        expression: `(${pageMetricsExpression.toString()})()`,
        returnByValue: true,
        awaitPromise: true,
      });
      if (evaluated.exceptionDetails) {
        consoleErrors.push({ viewport: viewport.name, type: 'error', text: sanitizeBrowserText(evaluated.exceptionDetails.text || 'Runtime.evaluate failed') });
        continue;
      }
      evaluated.result.value.images = preparedImages.result?.value || {};
      evaluated.result.value.presentation = presentation.result?.value || {status:'failed',panels:[{title:'验收',problems:['PRESENTATION_CHECK_FAILED']}]};
      evaluated.result.value.data_labels = await labelChecks.readDataLabels(async fn => {
        const checked = await cdp.send('Runtime.evaluate', {expression: `(${fn.toString()})()`, returnByValue: true});
        if (checked.exceptionDetails) throw new Error('LABEL_CHECK_UNAVAILABLE');
        return checked.result?.value;
      });
      const titleMetrics = await cdp.send('Runtime.evaluate', {
        expression: `(${pageTitleMetrics.toString()})()`, returnByValue: true,
      });
      if (titleMetrics.exceptionDetails) throw new Error('Page title checks failed to execute');
      evaluated.result.value.pageTitle = titleMetrics.result?.value || null;
      const assetInfoMetrics = await cdp.send('Runtime.evaluate', {
        expression: `(${assetInfoSelectionMetrics.toString()})()`, returnByValue: true,
      });
      if (assetInfoMetrics.exceptionDetails) throw new Error('Company selection checks failed to execute');
      evaluated.result.value.assetInfo = assetInfoMetrics.result?.value || null;
      const designMetrics = await cdp.send('Runtime.evaluate', {
        expression: `(${dashboardDesignMetrics.toString()})(${JSON.stringify(options.dashboardDesignOptions)})`, returnByValue: true,
      });
      if (designMetrics.exceptionDetails) throw new Error('Dashboard design checks failed to execute');
      evaluated.result.value.dashboardDesign = designMetrics.result?.value || null;
      evaluated.result.value.shareModal = shareModalMetrics?.result?.value || null;
      evaluated.result.value.shareShellHeader = shareShellHeader;
      const liveRequests=[...deniedBindings];
      for (const response of liveResponses) {
        let entry={action:response.action,http:response.http,business_ok:false,output_count:0};
        try {
          const body=await cdp.send('Network.getResponseBody',{requestId:response.requestId});
          entry=liveResponse(response.action,response.http,body.base64Encoded?Buffer.from(body.body,'base64').toString('utf8'):body.body);
        } catch { /* Missing network body cannot prove success. */ }
        liveRequests.push({...entry,...observedBindings.get(response.requestId)});
      }
      if (options.captureHtml && documentHtml === null) {
        const outer = await cdp.send('Runtime.evaluate', { expression: 'document.documentElement.outerHTML', returnByValue: true });
        if (!outer.exceptionDetails && typeof outer.result?.value === 'string') documentHtml = outer.result.value;
      }
      results.push({ ...viewportResult(viewport, evaluated.result.value, options), liveRequests, document_sha256: documentSha256, document_status: documentStatus });
    }
    ws.close();
    const out = { checked: true, engine: 'system-browser', browser: browserPath, viewports: results, consoleErrors, nonCoreWarnings, imageNetworkErrors };
    if (documentHtml !== null) Object.defineProperty(out, 'documentHtml', { value: documentHtml, enumerable: false });
    return out;
  } catch (err) {
    return { checked: false, skipped: true, reason: err && err.message ? err.message : String(err), browser: browserPath };
  } finally {
    try {
      proc.kill();
    } catch {}
    try {
      fs.rmSync(userDataDir, { recursive: true, force: true });
    } catch {}
  }
}

async function browserChecks(v, options = {}) {
  const url = targetUrl(v);
  const pw = await loadPlaywright();
  let playwrightError = '';
  if (pw) {
    try {
      return await playwrightBrowserChecks(pw, url, options);
    } catch (err) {
      playwrightError = err && err.message ? err.message : String(err);
    }
  }

  const fallback = await cdpBrowserChecks(url, options);
  if (fallback.checked) {
    if (playwrightError) fallback.playwright_error = playwrightError;
    return fallback;
  }
  const prefix = pw
    ? `playwright failed: ${playwrightError}`
    : 'playwright package is not available';
  return {
    checked: false,
    skipped: true,
    reason: `${prefix}; ${fallback.reason}`,
    browser: fallback.browser || '',
  };
}

// A4 (Error-as-Documentation): attach a short, actionable fix hint per gate
// code so the model can correct the HTML in one step without reading docs.
function fixHintsFor(entries) {
  const hints = {};
  for (const entry of entries || []) {
    const codes = String(entry || '').match(/[A-Z][A-Z0-9_]{4,}/g) || [];
    const code = codes.length ? codes[codes.length - 1] : '';
    if (code && !hints[code]) {
      const hint = DESIGN_FIX_HINTS[code];
      if (hint) hints[code] = hint;
    }
  }
  return hints;
}

function summarize(staticResult, browserResult, options) {
  const problems = [...staticResult.problems];
  const warnings = [];
  const nonCoreWarnings = [...(browserResult.nonCoreWarnings || [])];
  if (browserResult.checked) {
    for (const r of browserResult.viewports) {
      for (const problem of r.assetInfo?.problems || []) problems.push(`${r.viewport}: ${problem}`);
      for (const problem of bindingProblems(managedPolicy,r.liveRequests || [],options.requireLiveData)) problems.push(`${r.viewport}: ${problem}`);
      if (options.requireLiveData) for (const problem of liveRequestProblems(r.liveRequests,r.runtime)) problems.push(`${r.viewport}: ${problem}`);
      for (const problem of chartPresentationProblems(r.presentation)) problems.push(`${r.viewport}: ${problem}`);
      if(r.presentation?.status==='degraded') warnings.push(`${r.viewport}: 图表资源不可用，已验证数据表替代`);
      if(r.presentation?.source==='cdn') warnings.push(`${r.viewport}: 主图表源不可用，已切换备用图表源`);
      for (const problem of pageTitleProblems(r.pageTitle, expectedTitle)) problems.push(`${r.viewport}: ${problem}`);
      const headerProblems = options.checkShareShellHeader === true ? shareShellHeaderProblems(r.shareShellHeader) : [];
      for (const problem of headerProblems) problems.push(`${r.viewport}: ${problem}`);
      if (options.checkLayout !== false && r.horizontalOverflow) problems.push(`${r.viewport}: 存在横向溢出`);
      else if (options.checkLayout === false && options.checkMobileOverflow === true && r.width <= 680 && r.horizontalOverflow) {
        // 发布冒烟的移动溢出单项：只断言 scrollWidth，不跑完整布局检查。
        problems.push(`${r.viewport}: 移动视口存在横向溢出`);
      }
      // P0（2026-12-29）口径拉齐：设计底线一律硬阻断（数据真实性红线、主标题/
      // 正文缺失等任何档位都不放松）；唯一例外是 public-smoke 冒烟把"首屏缺少
      // 可读的核心数据证据"这一条排版建议降为软提示——前置拦截在本地严格验收
      // （self-built 五视口）与 hybrid-v1 静态首屏门禁，避免"本地通过、公网冒烟
      // 独报"的判定分裂。
      const designGate = dashboardDesignGate(r.viewport, r.dashboardDesign, {
        profileName: options.profileName || '',
        required: options.dashboardDesignOptions?.required === true,
      });
      for (const problem of designGate.problems) problems.push(problem);
      // Soft design warnings (missing design root, small table fonts, …) are
      // diagnostics only: they never fail the verification.
      for (const warning of designGate.warnings) warnings.push(warning);
      // 桌面端挤压布局软告警（LAYOUT_SQUEEZE）：只进 warnings，绝不进 problems，
      // 保证命中后验收 code 仍为 0，不阻断上线。
      for (const item of (r.layoutSqueezeWarnings || [])) {
        const coverage = item.coverage_pct != null ? ` coverage=${item.coverage_pct}%` : '';
        warnings.push(`${r.viewport}: LAYOUT_SQUEEZE_${item.kind} ${item.selector} width=${item.width} height=${item.height}${coverage} 桌面端布局疑似被挤压（软告警，不阻断上线）`);
      }
      // P0（2026-12-30）hybrid-v1 几何美学硬门禁：同行高度严重失衡 / 单带大面积
      // 死白属于确定性排版缺陷，进 problems 阻断（仅桌面视口、仅 hybrid-v1 多列带）。
      if (options.checkLayout !== false) {
        for (const item of (r.layoutBandProblems || [])) {
          if (item.kind === 'ROW_HEIGHT_IMBALANCE') {
            problems.push(`${r.viewport}: LAYOUT_ROW_HEIGHT_IMBALANCE ${item.selector} R_h=${item.ratio} maxH=${item.maxHeight} minH=${item.minHeight} diff=${item.diff} 同行并排槽位真实内容高度严重失衡（R_h>1.65 且差>260px；把长表/动态榜单改为独占全宽 Band）`);
          } else if (item.kind === 'BAND_DEAD_SPACE') {
            problems.push(`${r.viewport}: LAYOUT_BAND_DEAD_SPACE ${item.selector} V_dead=${item.deadPct}% width=${item.width} height=${item.height} 多列带大面积死白（V_dead>20%；收口孤儿半行或重排该带）`);
          }
        }
      }
      if (!r.hasH1) problems.push(`${r.viewport}: 缺少可见 h1`);
      if (r.placeholderHits.length) problems.push(`${r.viewport}: 占位符残留 ${r.placeholderHits.join(', ')}`);
      if (r.placeholderOnly) problems.push(`${r.viewport}: 核心内容疑似全是占位符`);
      if (r.runtime && r.runtime.pending > 0) problems.push(`${r.viewport}: 数据运行态仍有 ${r.runtime.pending} 个 pending`);
      if (r.runtime && r.runtime.status === 'error') problems.push(`${r.viewport}: 数据运行时失败: ${r.runtime.error || '未知错误'}`);
      if (r.failureTextHits.length) problems.push(`${r.viewport}: 页面显示失败状态 ${r.failureTextHits.join(', ')}`);
      for (const item of (r.hiddenAttr?.items || [])) {
        problems.push(`${r.viewport}: HIDDEN_ATTR_OVERRIDDEN ${item.selector} display=${item.display}${item.text ? ` "${item.text}"` : ''}`);
      }
      for (const item of (r.emptyTables?.items || [])) {
        problems.push(`${r.viewport}: EMPTY_TABLE_BODY ${item.selector} 表头存在但 tbody 无任何数据行（把 rows 绑定到 dataSource 快照或直接写 props.rows）`);
      }
      if (r.loadingTextHits.length && r.runtime && r.runtime.pending === 0) {
        problems.push(`${r.viewport}: 数据完成后仍显示加载态 ${r.loadingTextHits.join(', ')}`);
      }
      if (r.runtime && r.runtime.status === 'ready' && r.runtime.pending === 0) {
        for (const emptyValue of (r.liveValues?.emptyValues || [])) {
          problems.push(`${r.viewport}: LIVE_VALUE_EMPTY ${emptyValue.selector || ''}=${emptyValue.value || ''}`.trim());
        }
      }
      if (r.stockComparison?.required) {
        const comparison = r.stockComparison;
        if (comparison.error) {
          problems.push(`${r.viewport}: 股票对比配置无法解析: ${comparison.error}`);
        } else {
          if (!comparison.chartPresent) problems.push(`${r.viewport}: 股票对比图未初始化`);
          if (comparison.canvasCount <= 0) problems.push(`${r.viewport}: 股票对比图没有最终 canvas`);
          for (const [index, name] of (comparison.expectedSeries || []).entries()) {
            const aliases = (comparison.expectedSeriesAliases || [])[index] || [name];
            const series = (comparison.series || []).find(item => aliases.includes(item.name));
            if (!series) {
              problems.push(`${r.viewport}: 股票对比图缺少序列 ${name}`);
            } else if (series.pointCount <= 0) {
              problems.push(`${r.viewport}: 股票对比图序列无有效点 ${name}`);
            }
          }
          const primaryName = (comparison.expectedSeries || [])[0];
          const benchmarkName = (comparison.expectedSeries || [])[1];
          const primaryAliases = (comparison.expectedSeriesAliases || [])[0] || [primaryName];
          const primary = (comparison.series || []).find(item => primaryAliases.includes(item.name));
          const benchmarkAliasesForOverlap = (comparison.expectedSeriesAliases || [])[1] || [benchmarkName];
          const benchmarkForOverlap = (comparison.series || []).find(item => benchmarkAliasesForOverlap.includes(item.name));
          if (primary && benchmarkForOverlap) {
            const minimumExpectedOverlap = Math.max(1, Math.floor(Math.min(primary.pointCount, benchmarkForOverlap.pointCount) * 0.5));
            if (comparison.overlapPointCount <= 0) {
              problems.push(`${r.viewport}: 股票对比序列没有共同有效交易日，日期轴可能未归一化`);
            } else if (comparison.overlapPointCount < minimumExpectedOverlap) {
              problems.push(`${r.viewport}: 股票对比序列共同有效交易日过少 (${comparison.overlapPointCount}/${minimumExpectedOverlap})`);
            } else if (comparison.latestCommonLag != null && comparison.latestCommonLag > 5) {
              problems.push(`${r.viewport}: 股票对比序列最近共同交易日落后 ${comparison.latestCommonLag} 个横轴位置`);
            }
          }
          const benchmarkAliases = (comparison.expectedSeriesAliases || [])[1] || [benchmarkName];
          const benchmark = (comparison.series || []).find(item => benchmarkAliases.includes(item.name));
          if (benchmark && benchmark.yAxisIndex !== 1) {
            problems.push(`${r.viewport}: 股票对比基准未绑定右侧 Y 轴 ${benchmarkName}`);
          }
          if ((comparison.yAxes || []).length < 2) problems.push(`${r.viewport}: 股票对比图缺少双 Y 轴`);
          if (!(comparison.yAxes || []).some(axis => axis.position === 'right')) {
            problems.push(`${r.viewport}: 股票对比图缺少右侧 Y 轴`);
          }
          for (const [index, name] of (comparison.expectedSeries || []).entries()) {
            const aliases = (comparison.expectedSeriesAliases || [])[index] || [name];
            if (!aliases.some(alias => (comparison.tableHeaders || []).includes(alias))) {
              problems.push(`${r.viewport}: 股票对比数据表缺少列 ${name}`);
            }
          }
        }
      }
      if ((r.images?.broken || []).length) problems.push(`${r.viewport}: 存在无法解码或零宽图片`);
      if (Number(r.images?.managedTotal || 0) > Number(r.images?.managedInPosterTarget || 0)) {
        problems.push(`${r.viewport}: 同域 WebP 未全部包含在分享海报目标内`);
      }
      if (Number(r.images?.managedTotal || 0) > 0 && !r.images?.posterCanvasExportable) {
        problems.push(`${r.viewport}: 分享海报 canvas 无法导出`);
      }
      if (options.minVisibleFontPx > 0 && Number(r.visibleFonts?.minimumPx || 0) < options.minVisibleFontPx) {
        const sample = (r.visibleFonts?.smallest || [])[0];
        problems.push(`${r.viewport}: 可见文字最小计算字号 ${r.visibleFonts?.minimumPx || 0}px 小于 ${options.minVisibleFontPx}px${sample ? ` (${sample.label}: ${sample.text})` : ''}`);
      }
      if (options.checkShareModal) {
        const share = r.shareModal || {};
        if (!share.present) {
          problems.push(`${r.viewport}: 公共分享弹层合同缺失 ${Array.isArray(share.missing) ? share.missing.join(', ') : ''}`.trim());
        } else {
          if (!share.opened) problems.push(`${r.viewport}: 分享弹层无法打开`);
          if (!share.posterReady) problems.push(`${r.viewport}: 分享海报未生成可用 PNG 预览`);
          if (!share.dialogWithinViewport) problems.push(`${r.viewport}: 分享弹层超出目标视口`);
          if (!share.pageScrollStable) problems.push(`${r.viewport}: 打开分享弹层改变了页面滚动位置`);
          const badButtons = (share.buttons || []).filter(button => !button.visible || !button.withinViewport || !button.reachable
            || (r.width <= 680 && (button.width < 44 || button.height < 44)));
          if (badButtons.length) problems.push(`${r.viewport}: 分享操作不可达${r.width <= 680 ? '或小屏点击目标小于 44px' : ''} (${badButtons.map(button => button.id).join(', ')})`);
          const failedActions = Object.entries(share.outcomes || {}).filter(([, ok]) => !ok).map(([name]) => name);
          if (failedActions.length) problems.push(`${r.viewport}: 分享操作处理路径未响应 (${failedActions.join(', ')})`);
          if (r.width <= 680 && Number(share.columnCount || 0) !== 2) problems.push(`${r.viewport}: 小屏分享操作区不是 2×2`);
        }
      }
    }
    const unresolved = browserResult.consoleErrors.filter(error => {
      const view = browserResult.viewports.find(v=>v.viewport===error.viewport);
      const presentation = view?.presentation;
      const handled = presentation && presentation.status !== 'failed' && presentation.panels.length > 0 &&
        /CORS|Failed to load resource|net::|Refused to load the script/i.test(error.text || '') &&
        presentation.dependencyAttempts.some(a=>a.status!=='pending' && a.status!=='ready' && String(error.text).includes(a.url));
      if(handled)nonCoreWarnings.push({...error,reason:'handled_chart_dependency_failure'});
      return !handled;
    });
    if (unresolved.length) problems.push('控制台存在核心接口/运行时错误');
    if ((browserResult.imageNetworkErrors || []).length) problems.push('图片请求存在 requestfailed 或非 2xx 响应');
  } else {
    const warning = `浏览器视口检查未执行: ${browserResult.reason}`;
    warnings.push(warning);
    if (options.requireBrowser) problems.push(warning);
  }
  return {
    ok: problems.length === 0,
    problems,
    warnings,
    fix_hints: fixHintsFor([...problems, ...warnings]),
    presentation: browserResult.checked ? {status:(browserResult.viewports||[]).some(r=>r.presentation?.status==='failed')?'failed':(browserResult.viewports||[]).some(r=>r.presentation?.status==='degraded')?'degraded':'normal',viewports:(browserResult.viewports||[]).map(r=>({viewport:r.viewport,...(r.presentation||{})}))} : null,
    non_core_console_warnings: nonCoreWarnings,
    security_mode: options.relaxSecurity ? 'disabled-web-security' : 'default',
  };
}

function verifierDigest() {
  // Must match page_quality.py's validator digest: same four files, same order.
  const root = path.dirname(fileURLToPath(import.meta.url));
  const names = ['verify_page.mjs', 'verification_profiles.mjs', 'dashboard_design_checks.mjs', 'page_title_checks.mjs'];
  return crypto.createHash('sha256').update(Buffer.concat(names.map(name => fs.readFileSync(path.join(root, name))))).digest('hex');
}

function localHtmlSha256(v) {
  if (isUrl(v)) return null;
  try {
    const parts = splitLocalTarget(v);
    const abs = path.isAbsolute(parts.file) ? parts.file : path.resolve(process.cwd(), parts.file);
    return crypto.createHash('sha256').update(fs.readFileSync(abs)).digest('hex');
  } catch {
    return null;
  }
}

function updateManifest(file, verification, target) {
  if (!file) return;
  const abs = path.isAbsolute(file) ? file : path.resolve(process.cwd(), file);
  if (!fs.existsSync(abs)) return;
  const data = JSON.parse(fs.readFileSync(abs, 'utf8'));
  const record = verification && typeof verification === 'object' && !Array.isArray(verification) ? { ...verification } : verification;
  if (record && typeof record === 'object' && record.code === 0 && record.browser?.checked === true) {
    // Local full-viewport acceptance receipt: lets the publisher skip a repeat
    // Chromium run for byte-identical HTML under an equal-or-stricter profile.
    const htmlSha256 = localHtmlSha256(target);
    if (htmlSha256) {
      Object.assign(record, { html_sha256: htmlSha256, verifier_digest: verifierDigest(), profile: record.verification_profile || null });
    }
  }
  data.verification = Object.assign({}, data.verification || {}, { page_verify: record });
  fs.writeFileSync(abs, JSON.stringify(data, null, 2), 'utf8');
}

function viewportHasProblems(result, name) {
  const prefix = `${name}: `;
  return (result.problems || []).some(problem => String(problem).startsWith(prefix));
}

// A3 (warnings aggregation): a multi-table page can emit 300+ soft warnings per
// run (e.g. TABLE_FONT_TOO_SMALL per cell), bloating compact stdout to 100KB+.
// Group warnings by gate code: keep every distinct code visible (1 sample each,
// second samples up to a total cap) plus counts; the full list always survives
// on disk because aggregation marks the report as trimmed (see finish()).
function warningCode(text) {
  const s = String(text || '');
  const codes = s.match(/[A-Z][A-Z0-9_]{4,}/g);
  if (codes && codes.length) return codes[codes.length - 1];
  const head = s.replace(/^\s*[^:：]{1,24}:\s*/, '').slice(0, 24).trim();
  return head || 'UNCODED_WARNING';
}

function aggregateWarnings(warnings) {
  const WARNING_SAMPLE_MAX_PER_CODE = 2;
  const WARNING_KEPT_MAX = 20;
  const list = (Array.isArray(warnings) ? warnings : []).map(item => String(item || ''));
  const groups = new Map();
  for (const text of list) {
    const code = warningCode(text);
    let group = groups.get(code);
    if (!group) {
      group = { code, count: 0, samples: [] };
      groups.set(code, group);
    }
    group.count += 1;
    if (group.samples.length < WARNING_SAMPLE_MAX_PER_CODE) group.samples.push(text);
  }
  const summary = [...groups.values()];
  // Keep the first sample of EVERY code so no gate disappears from stdout
  // (soft-gate collection and triage depend on seeing each code at least once),
  // then top up with second samples inside the total cap.
  const kept = summary.map(group => group.samples[0]).filter(Boolean);
  for (const group of summary) {
    if (kept.length >= WARNING_KEPT_MAX) break;
    if (group.samples.length > 1) kept.push(group.samples[1]);
  }
  return { total: list.length, summary, kept, dropped: list.length - kept.length };
}

function slimWarnings(report, key) {
  if (!Array.isArray(report[key])) return false;
  const aggregated = aggregateWarnings(report[key]);
  if (aggregated.dropped <= 0) return false;
  report[key] = aggregated.kept;
  report.warnings_total = aggregated.total;
  report.warnings_summary = aggregated.summary;
  return true;
}

function slimViewportWarnings(viewport) {
  let trimmed = false;
  if (Array.isArray(viewport.warnings)) {
    const aggregated = aggregateWarnings(viewport.warnings);
    if (aggregated.dropped > 0) {
      viewport.warnings = aggregated.kept;
      viewport.warnings_total = aggregated.total;
      viewport.warnings_summary = aggregated.summary;
      trimmed = true;
    }
  }
  if (viewport.dashboardDesign && Array.isArray(viewport.dashboardDesign.warnings)) {
    const aggregated = aggregateWarnings(viewport.dashboardDesign.warnings);
    if (aggregated.dropped > 0) {
      viewport.dashboardDesign = {
        ...viewport.dashboardDesign,
        warnings: aggregated.kept,
        warnings_total: aggregated.total,
        warnings_summary: aggregated.summary,
      };
      trimmed = true;
    }
  }
  return trimmed;
}

// Default compact trimming keeps every status field intact while dropping the
// bulky raw samples of passing viewports; failing viewports stay complete and
// the full report is preserved on disk (see finish()).
function compactReport(result) {
  if (!compactMode) return { report: result, trimmed: false };
  let trimmed = false;
  const report = { ...result };
  if (slimWarnings(report, 'warnings')) trimmed = true;
  if (Array.isArray(report.browser?.viewports)) {
    report.browser = { ...report.browser, viewports: report.browser.viewports.map(viewport => {
      if (viewportHasProblems(result, viewport.viewport)) return viewport;
      const slim = { ...viewport };
      if (slimViewportWarnings(slim)) trimmed = true;
      if (slim.visibleFonts && Array.isArray(slim.visibleFonts.smallest) && slim.visibleFonts.smallest.length) {
        slim.visibleFonts = { ...slim.visibleFonts, smallest: [] };
        trimmed = true;
      }
      if (slim.cover && slim.cover.rootFound !== true) {
        slim.cover = { rootFound: false, visible: slim.cover.visible === true };
        trimmed = true;
      }
      return slim;
    }) };
  }
  return { report, trimmed };
}

async function finish(result, exitCode) {
  updateManifest(manifestPath, result, target);
  const { report, trimmed } = compactReport(result);
  if (trimmed) {
    const sink = reportFile
      ? (path.isAbsolute(reportFile) ? reportFile : path.resolve(process.cwd(), reportFile))
      : path.join(os.tmpdir(), `qbv-verify-report-${process.pid}-${Date.now()}.json`);
    try {
      fs.mkdirSync(path.dirname(sink), { recursive: true });
      fs.writeFileSync(sink, JSON.stringify(result, null, 2), 'utf8');
      report.report_file = sink;
    } catch {}
  }
  await emit(report);
  process.exit(exitCode);
}

function fontSizeProblem(label, info, min, max) {
  if (!info || !info.text) return '';
  const size = Number(info.size || 0);
  if (size < min || size > max) return `${label}字号不在统一范围 (${size}px, expected ${min}-${max}px)`;
  return '';
}

const NETWORK_ERROR_RE = /net::ERR_|ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|ETIMEDOUT|EHOSTUNREACH|ENETUNREACH|UND_ERR|CERT_|SSL|TLS|certificate|timeout|Timeout|fetch failed|socket hang up|page navigation failed|HTTP 5\d\d/;

// Navigation failures (DNS/TLS/timeout/connection) and 5xx documents are reachability, not content.
function browserNetworkFailure(browserResult) {
  if (!browserResult) return false;
  if (!browserResult.checked) return NETWORK_ERROR_RE.test(String(browserResult.reason || ''));
  return (browserResult.viewports || []).some(v => Number(v.document_status || 0) >= 500);
}

// URL targets only. The browser's own document request is authoritative when
// Node's fetch (no proxy, separate DNS/TLS stack) cannot reach the page.
async function resolveHtml(v) {
  if (!isUrl(v)) return { html: await readHtml(v), source: 'fetch', fetchError: null };
  try {
    const fetched = await fetchPublicHtml(v);
    return { html: fetched.html, source: 'fetch', fetchError: null, fetchAttempts: fetched.attempts };
  } catch (err) {
    if (!(err instanceof HtmlFetchError)) throw err;
    return { html: null, source: null, fetchError: err };
  }
}

try {
  const resolved = await resolveHtml(target);
  if (resolved.html === null && (cardRuntimeOnly || cardRuntimeStructureOnly)) throw resolved.fetchError;
  if (resolved.html === null) {
    // Node fetch failed: run the browser first and use its document as the static source.
    const browserOptions = {
      requireLiveData,
      profileName: verificationProfile.name,
      dashboardDesignOptions: dashboardDesignOptions(verificationProfile.requireDashboardDesign),
      checkShareModal: verificationProfile.checkShareModal,
      checkShareShellHeader: verificationProfile.checkShareShellHeader,
      checkMobileOverflow: verificationProfile.checkMobileOverflow,
      minVisibleFontPx,
      relaxSecurity: false,
      captureHtml: true,
    };
    const browserResult = await browserChecks(target, browserOptions);
    const fetchFailure = { message: resolved.fetchError.message, attempts: resolved.fetchError.attempts };
    const browserHtml = browserResult.checked && typeof browserResult.documentHtml === 'string' ? browserResult.documentHtml : null;
    const documentFailed = browserResult.checked && (browserResult.viewports || []).some(v => Number(v.document_status || 0) >= 400);
    if (!browserHtml || documentFailed) {
      // Both stacks failed. Node-side DNS/TLS/timeout/5xx, or a browser that could
      // not navigate, means "unreachable from here"; an HTTP 4xx answer is content.
      const network = resolved.fetchError.network || browserNetworkFailure(browserResult)
        || (!browserResult.checked && !(resolved.fetchError.attempts || []).some(a => a.status && a.status < 500));
      const problems = [resolved.fetchError.message];
      if (!browserResult.checked) problems.push(`浏览器导航也失败: ${browserResult.reason}`);
      else if (documentFailed) problems.push(`浏览器主文档返回 HTTP ${(browserResult.viewports || []).map(v => v.document_status).join('/')}`);
      else problems.push('浏览器未能读取主文档 HTML');
      const result = {
        code: 1, target, verification_profile: verificationProfile.name,
        verification_level: browserResult.checked ? 'browser' : 'static-only',
        require_browser: requireBrowser, failure_kind: network ? 'network_unreachable' : 'content',
        html_source: null, fetch_error: fetchFailure, browser: browserResult,
        warnings: [], problems,
      };
      await finish(result, 1);
    }
    const staticResult = staticChecks(browserHtml);
    const cardRuntimeResult = cardRuntime ? await cardRuntimeChecks(browserHtml, {
      requireBrowser, structureOnly: false, requireVisualContract: requireCardVisualContract, screenshotPath: cardScreenshotPath,
    }) : { ok: true, problems: [] };
    const summary = summarize(staticResult, browserResult, { requireBrowser, checkLayout: verificationProfile.checkLayout, ...browserOptions });
    if (cardRuntimeResult.problems.length) { summary.ok = false; summary.problems.push(...cardRuntimeResult.problems); }
    if (cardRuntimeResult.warnings?.length) summary.warnings.push(...cardRuntimeResult.warnings);
    summary.warnings.push(`Node fetch 未能读取公开页面，静态检查改用浏览器文档: ${resolved.fetchError.message}`);
    const result = {
      code: summary.ok ? 0 : 1, target, verification_profile: verificationProfile.name,
      verification_level: 'browser', require_browser: requireBrowser,
      min_visible_font_px: minVisibleFontPx || null, extra_viewports: extraViewports,
      card_runtime: cardRuntime, card_runtime_only: false,
      html_source: 'browser', fetch_error: fetchFailure,
      ...(summary.ok ? {} : { failure_kind: 'content' }),
      static: staticResult, card_runtime_check: cardRuntimeResult, browser: browserResult,
      data_labels: labelChecks.summarizeDataLabels(browserResult), security_mode: summary.security_mode, presentation: summary.presentation,
      non_core_console_warnings: summary.non_core_console_warnings, warnings: summary.warnings, problems: summary.problems,
      fix_hints: summary.fix_hints,
    };
    await finish(result, summary.ok ? 0 : 1);
  }
  const html = resolved.html;
  const urlTarget = isUrl(target);
  const staticResult = staticChecks(html);
  const cardRuntimeResult = cardRuntime ? await cardRuntimeChecks(html, {
    requireBrowser: requireBrowser || cardRuntimeOnly,
    structureOnly: cardRuntimeStructureOnly,
    requireVisualContract: requireCardVisualContract,
    screenshotPath: cardScreenshotPath,
  }) : { ok: true, problems: [] };
  if (cardRuntimeStructureOnly) {
    const problems = [...(staticResult.problems || []), ...(cardRuntimeResult.problems || [])];
    const result = {
      code: problems.length ? 1 : 0,
      target,
      verification_profile: verificationProfile.name,
      verification_level: 'card-runtime-structure',
      require_browser: false,
      card_runtime: true,
      card_runtime_only: false,
      card_runtime_structure_only: true,
      static: staticResult,
      card_runtime_check: cardRuntimeResult,
      browser: {
        checked: false,
        skipped: true,
        reason: '--card-runtime-structure-only 在任何取数和浏览器启动前完成',
        viewports: [],
        consoleErrors: [],
      },
      warnings: [],
      problems,
    };
    await finish(result, problems.length ? 1 : 0);
  }
  if (cardRuntimeOnly) {
    const artifactHydrate = cardRuntimeResult.artifact_hydrate || {};
    const result = {
      code: cardRuntimeResult.ok ? 0 : 1,
      target,
      verification_profile: verificationProfile.name,
      verification_level: artifactHydrate.checked ? 'card-runtime-artifact' : 'card-runtime-static',
      require_browser: requireBrowser,
      card_runtime: true,
      card_runtime_only: true,
      static: staticResult,
      card_runtime_check: cardRuntimeResult,
      browser: {
        checked: false,
        skipped: true,
        reason: '--card-runtime-only skips full-page browser viewport checks',
        viewports: [],
        consoleErrors: [],
      },
      warnings: [],
      problems: cardRuntimeResult.problems,
    };
    await finish(result, cardRuntimeResult.ok ? 0 : 1);
  }
  const browserOptions = {
    requireLiveData,
    profileName: verificationProfile.name,
    dashboardDesignOptions: dashboardDesignOptions(verificationProfile.requireDashboardDesign),
    checkShareModal: verificationProfile.checkShareModal,
    checkShareShellHeader: verificationProfile.checkShareShellHeader,
    checkMobileOverflow: verificationProfile.checkMobileOverflow,
    minVisibleFontPx,
    // fork-local 在本地 file://(origin=null) 下放开同源策略，让真实取数能跑完渲染；
    // public-smoke 仍用浏览器默认安全策略，核心数据接口 CORS 仍严格拦截。
    relaxSecurity: !/^https?:/i.test(target) && ['fork-local', 'self-built'].includes(verificationProfile.name),
    // 跨视口取数回放缓存：仅本地 file:// 且非 public-smoke 时启用；
    // 公网目标保留真实请求，确保 CORS 与线上可用性逐视口实测。
    liveCache: !noLiveCache && !isUrl(target) && verificationProfile.name !== 'public-smoke',
  };
  const browserResult = await browserChecks(target, browserOptions);
  const summary = summarize(staticResult, browserResult, {
    requireBrowser,
    checkLayout: verificationProfile.checkLayout,
    ...browserOptions,
  });
  if (cardRuntimeResult.problems.length) {
    summary.ok = false;
    summary.problems.push(...cardRuntimeResult.problems);
  }
  if (cardRuntimeResult.warnings?.length) summary.warnings.push(...cardRuntimeResult.warnings);
  const result = {
    code: summary.ok ? 0 : 1,
    target,
    verification_profile: verificationProfile.name,
    verification_level: browserResult.checked ? 'browser' : 'static-only',
    require_browser: requireBrowser,
    min_visible_font_px: minVisibleFontPx || null,
    extra_viewports: extraViewports,
    card_runtime: cardRuntime,
    card_runtime_only: false,
    static: staticResult,
    card_runtime_check: cardRuntimeResult,
    browser: browserResult,
    data_labels: labelChecks.summarizeDataLabels(browserResult),
    security_mode: summary.security_mode, presentation: summary.presentation,
    non_core_console_warnings: summary.non_core_console_warnings,
    warnings: summary.warnings,
    problems: summary.problems,
    fix_hints: summary.fix_hints,
  };
  if (urlTarget) {
    result.html_source = 'fetch';
    if (resolved.fetchAttempts && resolved.fetchAttempts.length) result.fetch_retries = resolved.fetchAttempts;
    if (!summary.ok) result.failure_kind = browserNetworkFailure(browserResult) ? 'network_unreachable' : 'content';
  }
  await finish(result, summary.ok ? 0 : 1);
} catch (err) {
  const out = { code: 1, target, message: err && err.message ? err.message : String(err) };
  if (err instanceof HtmlFetchError) {
    out.fetch_error = { message: err.message, attempts: err.attempts };
    out.failure_kind = err.network ? 'network_unreachable' : 'content';
  }
  await finish(out, 1);
}
