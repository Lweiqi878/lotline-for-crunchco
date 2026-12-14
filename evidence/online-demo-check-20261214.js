async page => {
  const source = "https://lweiqi878.github.io/lotline-for-crunchco/";
  const prefix = "published";
  const errors = [], loads = [], widths = [];
  page.on('pageerror', err => errors.push(err.message));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) });
  page.on('request', r => { if (!r.url().startsWith("data:")) loads.push(r.url()); });
  const check=(v,n)=>{if(!v)throw Error(n)};
  const id=n=>page.locator('#'+n);
  const text=n=>id(n).innerText();
  const key=(w,h)=>page.setViewportSize({width:w,height:h});
  const shot=async(name)=>page.screenshot({path:'output/playwright/'+prefix+'-'+name+'.png'});
  await key(1440,960);
  if(source.startsWith("https://")) await page.goto(source,{waitUntil:'domcontentloaded',timeout:25000});
  else {await page.goto('about:blank'); await page.setContent(source);}
  await page.getByText('SCO issue open',{exact:true}).waitFor({state:'visible',timeout:4000});
  check((await text('on-time-detail')).includes('1,006 of 1,267'),'supplier counts');
  check((await text('short-orders'))==='32','shortfall tally');
  check((await text('humidity-summary'))==='84.0%','weather');
  check((await page.locator('#product option').count())===24,'catalog');
  check((await page.locator('#supplier-body tr').count())===6,'six suppliers');
  await id('product').selectOption('PART002');
  check((await text('lot-result')).includes('1,560'),'pick');
  await shot('desktop');
  await id('inspect-bakery').focus();
  await page.keyboard.press('Enter');
  check((await text('outstanding-heading')).includes('Golden Oven Bakery'),'supplier');
  check((await text('outstanding-status')).includes('6 purchase orders'),'open orders');
  check((await text('lead-time-values')).includes('215'),'on time history');
  check((await text('outstanding-orders')).includes('300 Each'),'first order');
  await shot('bakery');
  await page.keyboard.press('Escape');
  check(await id('outstanding-panel').isHidden(),'escape');
  await id('show-incomplete').click();
  check(await id('supplier-filter').inputValue()==='incomplete','filter');
  const productIds=await page.locator('#product option').evaluateAll(opts=>opts.map(o=>o.value));
  let products=0, lines=0,orders=0, histories=0;
  for(const date of ['2026-12-11','2026-12-25']){
    await id('as-of').selectOption(date);
    check((await text('date-note')).includes('No live updates'),'offline scope not visible');
    check((await text('short-orders'))===(date.endsWith('11')?'32':'138'),'scope count');
    if(date.endsWith('25')){
      check(await id('outstanding-panel').isHidden(),'stale panel');
      check(!(await text('weather-result')).includes('SCO issue open'),'stale alerts');
      check((await text('weather-result')).includes('no readings'),'no replay');
      check((await text('handover')).includes('Future deliveries are unknown'),'forecast guard');
    }
    for(const sku of productIds) {
      await id('product').selectOption(sku);
      check((await id('lot-result').getAttribute('data-product'))===sku,'stale product '+sku);
      check(['pick','no_eligible_lot'].includes(await id('lot-result').getAttribute('data-status')),'lot state');
      products++;
    }
    for(const row of await page.locator('#supplier-body button').all()) {
      await row.click();
      check(await id('lead-time-values').isVisible(),'missing history');
      check((await text('outstanding-status')).includes(date.endsWith('11')?'11 Dec':'25 Dec'),'wrong date');
      lines+=await page.locator('#outstanding-orders [data-line]').count();
      orders+=await page.locator('#outstanding-orders h4').count();
      histories++;
    }
  }
  check(lines===338 && histories===12 && products===48 && orders===170,'incomplete walkthrough '+[lines,histories,products,orders]);
  await id('as-of').selectOption('2026-12-11');
  await id('product').selectOption('PART002');
  for(const w of [1440,1024,880,740,590,480,390,320]) {
    await key(w,844);
    await id('inspect-bakery').click();
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    check(overflow<=0,'overflow '+w+' by '+overflow);
    check((await id('outstanding-heading').evaluate(el=>el.getBoundingClientRect().top))<180,'supplier below fold '+w);
    check((await text('outstanding-heading')).includes('Golden Oven Bakery'),'quick link '+w);
    if(w===390) await shot('mobile-bakery');
    await id('close-outstanding').click();
    await page.evaluate(()=>window.scrollTo(0,0));
    if(w===390 || w===320) await shot('mobile-'+w);
    widths.push(w);
  }
  check(!errors.length,errors.join(' / '));
  check(loads.length===(source.startsWith("https://")?1:0),'unexpected requests '+loads);
  return {products,histories,lines,orders,widths,keyboard:true,network:loads,errors};
}
