/** Executed in the inspected browser; keep this function self-contained.
 *
 * verify_page.mjs runs this function through BOTH the Playwright path
 * (page.evaluate(inspectChartPresentation)) and the CDP path
 * (`(${inspectChartPresentation.toString()})()`). Every helper below is
 * therefore defined INSIDE the function body: no module-level references,
 * no closures over outer constants — the serialized source must run standalone.
 */
export async function inspectChartPresentation() {
  // Wait for the visible default-state loading phase to settle. Panels hidden
  // inside tabs/<details> stay "pending" by design (lazy render on activation)
  // and must not hold this phase hostage; the interaction re-check below
  // verifies them through real page interaction instead.
  const deadline=Date.now()+10000;
  // Prefer the standard checkVisibility({checkVisibilityCSS:true}): newer
  // Chromium keeps layout boxes for closed <details> content (getClientRects()
  // non-empty), while checkVisibilityCSS:true still rejects visibility:hidden.
  const visible=el=>!!el && (typeof el.checkVisibility==='function'
    ? el.checkVisibility({checkVisibilityCSS:true})
    : !!(el.getClientRects().length) && getComputedStyle(el).visibility!=='hidden');
  while([...document.querySelectorAll('[data-qb-presentation="pending"]')].some(visible) && Date.now()<deadline)
    await new Promise(resolve=>setTimeout(resolve,50));
  // Single-panel presentation check (render error / pending / failed /
  // chart_ready instance+series+canvas / table_fallback contract).
  const checkPanel=el=>{
    const state=el.dataset.qbPresentation || 'failed';
    const item={title:el.dataset.qbPanelTitle || el.id || '面板',type:el.dataset.qbChartType || null,state,reason:el.dataset.qbFallbackReason || null,problems:[]};
    const evidence=el.__qbPresentationEvidence;
    if(el.dataset.qbRenderError)item.problems.push('PANEL_RENDER_ERROR: '+el.dataset.qbRenderError);
    if(state==='pending')item.problems.push('CHART_PRESENTATION_PENDING');
    else if(state==='failed')item.problems.push('CHART_PRESENTATION_FAILED');
    else if(state==='chart_ready') {
      const lib=window.__QB_ECHARTS_LOADER__?.library || window.echarts;
      const chart=lib?.getInstanceByDom?.(el);
      const option=chart?.getOption?.();
      const numeric=v=>typeof v==='number' && Number.isFinite(v) || Array.isArray(v)&&v.some(numeric) || v&&typeof v==='object'&&numeric(v.value);
      if(!chart || chart!==evidence?.chart || !option?.series?.some(s=>s.data?.some(numeric)))item.problems.push('CHART_INSTANCE_OR_SERIES_MISSING');
      if(![...el.querySelectorAll('canvas,svg')].some(node=>visible(node)&&node.getBoundingClientRect().width>0&&node.getBoundingClientRect().height>0))item.problems.push('CHART_DRAWING_MISSING');
    } else if(state==='table_fallback') {
      const headers=[...el.querySelectorAll('thead th')].map(c=>c.textContent);
      const rows=[...el.querySelectorAll('tbody tr')].map(r=>[...r.cells].map(c=>c.textContent));
      const notice=el.querySelector('[data-qb-chart-fallback-notice]');
      if(!visible(notice) || !notice.textContent.includes('已改为数据表展示'))item.problems.push('FALLBACK_NOTICE_MISSING');
      if(!evidence?.rows?.length || JSON.stringify(headers)!==JSON.stringify(evidence.headers) || JSON.stringify(rows)!==JSON.stringify(evidence.rows))item.problems.push('FALLBACK_DATA_MISMATCH');
      if(!visible(el.querySelector('table')))item.problems.push('FALLBACK_TABLE_HIDDEN');
      if(evidence?.dataLabel != null && el.getAttribute('data-qb-label-module')!==evidence.dataLabel)item.problems.push('FALLBACK_DATA_LABEL_CHANGED');
    }
    return item;
  };
  const isDrawingProblem=problem=>problem==='CHART_PRESENTATION_PENDING'||problem==='CHART_DRAWING_MISSING';
  const hasDrawing=el=>[...el.querySelectorAll('canvas,svg')].some(node=>node.getBoundingClientRect().width>0&&node.getBoundingClientRect().height>0);
  const cssEscape=value=>{
    const text=String(value);
    if(window.CSS&&typeof CSS.escape==='function')return CSS.escape(text);
    return text.replace(/[^a-zA-Z0-9_-]/g,ch=>'\\'+ch);
  };
  const attrEscape=value=>String(value).replace(/\\/g,'\\\\').replace(/"/g,'\\"');
  const clickable=btn=>!!btn&&!btn.disabled&&btn.getAttribute('aria-disabled')!=='true'&&visible(btn);
  const activeMarker=btn=>btn.getAttribute('aria-selected')==='true'||/\b(?:qbh-tab-active|active|current|on)\b/.test(String(btn.className||''));
  const isTabControl=node=>!!node&&(node.tagName==='BUTTON'||node.getAttribute('role')==='tab'||node.tagName==='A'||node.hasAttribute('data-tab')||node.hasAttribute('data-target')||node.hasAttribute('data-panel')||node.hasAttribute('data-view')||node.hasAttribute('data-section')||node.hasAttribute('data-qb-tab-id')||node.hasAttribute('onclick'));
  // Ancestors (the panel itself included) whose own state conceals the chart.
  // Collected innermost-first; activation walks them outermost-first.
  const hiddenAncestors=el=>{
    const chain=[];
    for(let node=el;node&&node!==document.body;node=node.parentElement){
      const concealed=node.hidden||(node.tagName==='DETAILS'&&!node.open)||getComputedStyle(node).display==='none';
      if(concealed)chain.push(node);
    }
    return chain;
  };
  const panelKeys=anc=>{
    const keys=new Set();
    const add=value=>{if(value!==undefined&&value!==null&&String(value)!=='')keys.add(String(value));};
    add(anc.id);
    add(anc.dataset?.tabPanel);add(anc.dataset?.panel);add(anc.dataset?.tab);
    add(anc.dataset?.section);add(anc.dataset?.view);
    const short=String(anc.id||'').replace(/^(?:tab|panel|pane|sec|section|view)[-_]/,'');
    if(short&&short!==anc.id)add(short);
    return keys;
  };
  // Sibling-panel / tab-bar index alignment fallback for pages whose tab
  // wiring carries none of the addressable attributes above.
  const indexedTabTrigger=anc=>{
    const parent=anc.parentElement;
    if(!parent)return null;
    const role=anc.getAttribute('role');
    const sibPanels=[...parent.children].filter(ch=>ch===anc||
      (ch.tagName===anc.tagName&&(ch.getAttribute('role')||'')===(role||'')&&
       (String(ch.className)===String(anc.className)||role==='tabpanel')));
    if(sibPanels.length<2)return null;
    const idx=sibPanels.indexOf(anc);
    const activeFlags=sibPanels.map(panel=>visible(panel));
    if(activeFlags.filter(Boolean).length!==1)return null;
    const activeIdx=activeFlags.indexOf(true);
    if(activeIdx===idx)return null;
    for(const list of document.querySelectorAll('[role="tablist"]')){
      const tabs=[...list.children].filter(isTabControl);
      if(tabs.length!==sibPanels.length)continue;
      if(clickable(tabs[idx]))return tabs[idx];
    }
    for(const group of document.querySelectorAll('body *')){
      const buttons=[...group.children].filter(ch=>ch.parentElement===group&&isTabControl(ch));
      if(buttons.length!==sibPanels.length)continue;
      const marked=buttons.filter(activeMarker);
      if(marked.length===1&&buttons.indexOf(marked[0])===activeIdx&&clickable(buttons[idx]))return buttons[idx];
    }
    return null;
  };
  // Locate the page's own tab trigger for a hidden panel, most specific first.
  const tabTriggerFor=anc=>{
    // 1) Official QBV TabGroup: data-qb-tab-panel <-> data-qb-tab-id.
    const qbTabId=anc.dataset?.qbTabPanel;
    if(qbTabId){
      const scope=anc.closest('.qbh-tabgroup')||document;
      const btn=scope.querySelector(`[data-qb-tab-id="${attrEscape(qbTabId)}"]`);
      if(clickable(btn))return btn;
    }
    // 2) ARIA standard: a control that declares aria-controls to this panel id.
    if(anc.id){
      const btn=document.querySelector(`[aria-controls="${cssEscape(anc.id)}"]`);
      if(clickable(btn))return btn;
    }
    const keys=panelKeys(anc);
    if(keys.size){
      // 3) data-* / href value match across the common trigger vocabulary.
      const candidates=document.querySelectorAll('button, [role="tab"], a[href^="#"], [data-tab], [data-target], [data-panel], [data-view], [data-section]');
      for(const btn of candidates){
        const ds=btn.dataset||{};
        const values=[ds.tab,ds.target,ds.panel,ds.view,ds.section,ds.qbTabId,btn.getAttribute('href')];
        const hit=values.some(value=>value!=null&&(keys.has(String(value))||keys.has(String(value).replace(/^#/,''))));
        if(hit&&clickable(btn))return btn;
      }
      // 4) Inline onclick argument match, e.g. switchTab('research').
      for(const btn of document.querySelectorAll('[onclick]')){
        if(!clickable(btn))continue;
        const quoted=[...String(btn.getAttribute('onclick')||'').matchAll(/(['"])([^'"\n]+)\1/g)].map(match=>match[2]);
        if(quoted.some(arg=>keys.has(arg)))return btn;
      }
    }
    // 5) Sibling-panel / tab-bar index alignment.
    return indexedTabTrigger(anc);
  };
  // The currently-active sibling of a tab trigger, for restoring the default tab.
  const previousActiveButton=btn=>{
    for(let bar=btn.parentElement,depth=0;bar&&depth<2;bar=bar.parentElement,depth++){
      const siblings=[...bar.children].filter(ch=>ch!==btn&&(ch.tagName===btn.tagName||isTabControl(ch)));
      const active=siblings.find(activeMarker);
      if(active)return active;
    }
    return null;
  };
  // Activate ONE hidden ancestor through the page's own interactive controls.
  // Never un-hides containers directly (no style.display writes, no hidden
  // removal, no chart.resize() on behalf of the page); a resize Event is the
  // only signal the page's own resize listeners may act on.
  const activateAncestor=(anc,restoreStack)=>{
    if(anc.tagName==='DETAILS'&&!anc.open){
      const summary=anc.querySelector(':scope > summary');
      restoreStack.push(()=>{
        if(summary&&anc.open)summary.click();
        if(anc.open){anc.open=false;anc.dispatchEvent(new Event('toggle'));}
      });
      summary?.click();
      if(!anc.open){anc.open=true;anc.dispatchEvent(new Event('toggle'));}
      window.dispatchEvent(new Event('resize'));
      return true;
    }
    const trigger=tabTriggerFor(anc);
    if(!trigger)return false;
    const previous=previousActiveButton(trigger);
    restoreStack.push(()=>{previous?.click();});
    trigger.click();
    window.dispatchEvent(new Event('resize'));
    return true;
  };
  // Give the page's own rAF(resize) callbacks time to run, then poll until the
  // panel leaves pending and the drawing occupies real pixels (max 1500ms).
  const waitInteractive=async el=>{
    const started=Date.now();
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    await new Promise(resolve=>setTimeout(resolve,100));
    while(Date.now()-started<1500){
      if(el.dataset.qbPresentation!=='pending'&&visible(el)&&hasDrawing(el))return true;
      await new Promise(resolve=>setTimeout(resolve,50));
    }
    return el.dataset.qbPresentation!=='pending'&&visible(el)&&hasDrawing(el);
  };
  // Expand-and-verify: activate hidden ancestors outermost-first, re-check the
  // panel BEFORE restoring, then strictly restore scroll + tab/details state in
  // reverse so later first-screen measurements see the original default view.
  const recheckAfterInteraction=async el=>{
    const scrollX=window.scrollX,scrollY=window.scrollY;
    const restoreStack=[];
    let missingTrigger=false;
    try{
      let becameVisible=false;
      for(const anc of hiddenAncestors(el).reverse()){
        if(!activateAncestor(anc,restoreStack)){missingTrigger=true;continue;}
        if(visible(el)){becameVisible=true;break;}
      }
      if(becameVisible)await waitInteractive(el);
      return {item:checkPanel(el),missingTrigger,becameVisible};
    }finally{
      while(restoreStack.length){try{restoreStack.pop()();}catch(_){}}
      window.scrollTo(scrollX,scrollY);
      await new Promise(resolve=>setTimeout(resolve,60));
    }
  };
  const panels=[];
  for(const el of document.querySelectorAll('[data-qb-presentation], [data-qb-render-error]')) {
    let item=checkPanel(el);
    if(!visible(el)&&item.problems.some(isDrawingProblem)) {
      const {item:checked,missingTrigger,becameVisible}=await recheckAfterInteraction(el);
      if(missingTrigger&&!becameVisible&&checked.problems.some(isDrawingProblem))
        checked.problems=checked.problems.map(problem=>isDrawingProblem(problem)?`隐藏容器无可用切换入口: ${problem}`:problem);
      item=checked;
    }
    panels.push(item);
  }
  const attempts=window.__QB_ECHARTS_LOADER__?.attempts || [];
  return {status:panels.some(p=>p.problems.length)?'failed':panels.some(p=>p.state==='table_fallback')?'degraded':'normal',panels,source:window.__QB_ECHARTS_LOADER__?.source || null,dependencyAttempts:attempts};
}

export function chartPresentationProblems(presentation) {
  return (presentation?.panels || []).flatMap(p=>p.problems.map(problem=>`${p.title}: ${problem}`));
}
