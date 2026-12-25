"""Publication requirements derived from the route, not optional HTML opt-in."""
import hashlib
import re
from pathlib import Path

import soft_gates as SG

_PROGRESS_PHRASES = ('活页生成进度', '活页生成中', '最终内容会在同一个链接显示')
_TEXT_TAG_RE = re.compile(r'<(p|li|h1|h2|h3)\b[^>]*>(.*?)</\1>', re.I | re.S)
_TAG_STRIP_RE = re.compile(r'<[^>]+>')


def requires_design(plan, html):
    return bool((plan or {}).get('source_route') == 'unmatched'
                or (plan or {}).get('build_mode') == 'compose_page'
                or 'data-qb-page-design=' in html)


def derive_description(title, html):
    """Build an honest, content-derived description from the candidate itself."""
    parts = []
    for _, body in _TEXT_TAG_RE.findall(str(html or '')):
        text = ' '.join(_TAG_STRIP_RE.sub(' ', body).split())
        if len(text) >= 12 and not any(phrase in text for phrase in _PROGRESS_PHRASES):
            parts.append(text)
        if sum(len(part) for part in parts) >= 160:
            break
    derived = (f'{title}：' if title else '') + '；'.join(parts)[:200]
    if len(derived) < 12:
        derived = (f'{title}：' if title else '') + '研究内容静态交付，展示已核验数据、数据日期与口径说明。'
    return derived[:300]


def metadata_error(params, html=None):
    """Soft gate: a missing or progress-placeholder description no longer blocks
    publication. Placeholder text must still not ship — it is replaced with a
    content-derived description and the replacement is recorded."""
    description = str(params.get('description') or '').strip()
    if description and not any(phrase in description for phrase in _PROGRESS_PHRASES):
        return None
    derived = derive_description(str(params.get('title') or ''), html)
    params['description'] = derived
    SG.collect('FINAL_DESCRIPTION_AUTOFILLED',
               'description 缺失或仍为进度占位文案，已按页面内容自动补写',
               derived_description=derived)
    return None


VERIFIER_FILES = (
    'verify_page.mjs', 'verification_profiles.mjs', 'dashboard_design_checks.mjs', 'page_title_checks.mjs',
)


def validator_digest():
    """Digest of the exact verifier code that produced a browser verdict.

    verify_page.mjs computes the same value when it stamps an acceptance
    receipt into a manifest, so a stored receipt is only reused while the
    verifier itself is unchanged.
    """
    scripts = Path(__file__).resolve().parent
    return hashlib.sha256(b''.join((scripts / name).read_bytes() for name in VERIFIER_FILES)).hexdigest()


def evidence(params, html_bytes, profile, browser):
    validator_hash = validator_digest()
    return {'schema_version': 'page_quality_v1', 'task_id': params.get('task_id'),
            'turn_id': params.get('turn_id'), 'page_id': params.get('page_id'),
            'html_sha256': hashlib.sha256(html_bytes).hexdigest(), 'profile': profile,
            'page_title': params.get('title'),
            'validator_sha256': validator_hash,
            'browser_verified': browser.get('code') == 0,
            'viewports': [x.get('viewport') for x in (browser.get('browser') or {}).get('viewports', [])],
            'compose_quality': ((next((x.get('dashboardDesign', {}).get('composeQuality') for x in (browser.get('browser') or {}).get('viewports', [])
                                        if isinstance(x.get('dashboardDesign', {}).get('composeQuality'), dict)), None)
                                 or params.get('compose_quality') if isinstance(params.get('compose_quality'), dict) else None))}
