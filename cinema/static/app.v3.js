(function () {
  // All amounts are represented as integer kopecks in the browser.
  // The authoritative price is supplied by the server in data-unit-price-cents.
  function initTicketPurchase() {
    const form = document.getElementById('purchaseForm');
    if (!form) return;

    const seats = [...document.querySelectorAll('.seat-tile input[type="checkbox"]:not(:disabled)')];
    const count = document.getElementById('selectedCount');
    const subtotal = document.getElementById('totalPrice');
    const total = document.getElementById('finalPrice');
    const discount = document.getElementById('discount');
    const buy = document.getElementById('buyButton');
    const problem = document.getElementById('priceError');
    const cents = Number.parseInt(form.dataset.unitPriceCents, 10);
    const validPrice = Number.isSafeInteger(cents) && cents > 0;
    const format = value => new Intl.NumberFormat('ru-RU', {
      style: 'currency', currency: 'RUB', minimumFractionDigits: 2,
      maximumFractionDigits: 2
    }).format(value / 100);

    function update() {
      const n = seats.filter(seat => seat.checked).length;
      const rawDiscount = (discount?.value || '').trim().replace(',', '.');
      const number = Number(rawDiscount);
      const discountCents = rawDiscount && Number.isFinite(number)
        ? Math.round(number * 100) : NaN;
      const validDiscount = Number.isSafeInteger(discountCents)
        && discountCents >= 0 && discountCents <= cents
        && (!discount || discount.checkValidity());

      if (count) count.textContent = String(n);
      if (subtotal) subtotal.textContent = validPrice ? format(n * cents) : '—';
      if (total) total.textContent = validPrice && validDiscount
        ? format(n * (cents - discountCents)) : '—';
      if (buy) buy.disabled = !validPrice || !validDiscount || n < 1 || n > 12;
      if (problem) {
        problem.hidden = validPrice;
        if (!validPrice) problem.textContent = 'Не удалось определить цену билета. Обновите страницу.';
      }
    }

    seats.forEach(seat => seat.addEventListener('change', update));
    discount?.addEventListener('input', update);
    discount?.addEventListener('change', update);
    update();
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initTicketPurchase);
  } else {
    initTicketPurchase();
  }
  function initCanvas(id) {
    const canvas = document.getElementById(id);
    if (!canvas) return null;
    const w = Math.max(250,canvas.parentElement.clientWidth),h = canvas.parentElement.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
    canvas.style.width=w+'px';canvas.style.height=h+'px';
    const ctx=canvas.getContext('2d');ctx.scale(ratio,ratio);
    return {ctx,w,h};
  }
  function drawRevenue(data){
    const graph=initCanvas('revenueChart');if(!graph)return;
    const {ctx,w,h}=graph;
    const m={l:64,r:24,t:20,b:35};const iw=w-m.l-m.r,ih=h-m.t-m.b;
    ctx.font='11px Segoe UI,Arial';ctx.textBaseline='middle';
    const arr=data.length?data:[{day:'—',net:0}];
    const max=Math.max(100,...arr.map(x=>x.net));const min=Math.min(0,...arr.map(x=>x.net));
    const hi=Math.ceil(max/100)*100,lo=Math.floor(min/100)*100;
    const y=v=>m.t+(hi-v)/(hi-lo)*ih;
    const x=i=>m.l+(arr.length===1?iw/2:i*iw/(arr.length-1));
    ctx.textAlign='right';
    for(let i=0;i<=4;i++){
      const value=lo+(hi-lo)*i/4,py=y(value);
      ctx.strokeStyle='#34476080';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(m.l,py);ctx.lineTo(w-m.r,py);ctx.stroke();
      ctx.fillStyle='#8495ad';ctx.fillText(Math.round(value).toLocaleString('ru-RU'),m.l-10,py);
    }
    ctx.textAlign='center';
    const tick=Math.max(1,Math.ceil(arr.length/6));
    for(let i=0;i<arr.length;i+=tick){ctx.fillStyle='#8395ae';ctx.fillText(arr[i].day.slice(5),x(i),h-12);}
    if(arr.length>1){
      ctx.beginPath();arr.forEach((p,i)=>i?ctx.lineTo(x(i),y(p.net)):ctx.moveTo(x(i),y(p.net)));
      ctx.lineTo(x(arr.length-1),y(lo));ctx.lineTo(x(0),y(lo));ctx.closePath();
      const grad=ctx.createLinearGradient(0,m.t,0,h);grad.addColorStop(0,'rgba(101,147,252,.32)');grad.addColorStop(1,'rgba(101,147,252,0)');
      ctx.fillStyle=grad;ctx.fill();
    }
    ctx.strokeStyle='#85a9ff';ctx.lineWidth=2.5;ctx.lineJoin='round';ctx.beginPath();
    arr.forEach((p,i)=>i?ctx.lineTo(x(i),y(p.net)):ctx.moveTo(x(i),y(p.net)));ctx.stroke();
    arr.forEach((p,i)=>{if(arr.length>45 && i%3)return;ctx.beginPath();ctx.arc(x(i),y(p.net),2.9,0,Math.PI*2);ctx.fillStyle='#8db1ff';ctx.fill();});
  }
  function drawFilms(data){
    const graph=initCanvas('filmChart');if(!graph)return;
    const {ctx,w,h}=graph;
    const films=data.filter(p=>p.net>0).slice(0,8);
    if(!films.length){ctx.fillStyle='#8090aa';ctx.font='12px Segoe UI';ctx.fillText('Нет данных о продажах',20,50);return;}
    const colors=['#648efe','#64cfad','#f1b86b','#c48aee','#80badd','#ed8e9f','#96bb7a','#e6c598'];
    const value=films.reduce((s,p)=>s+p.net,0);
    const cx=Math.min(120,w*.3),cy=Math.round(h*.49),r=Math.min(90,h*.32,w*.23);
    let angle=-Math.PI/2;
    films.forEach((f,i)=>{const next=angle+2*Math.PI*f.net/value;ctx.beginPath();ctx.moveTo(cx,cy);ctx.arc(cx,cy,r,angle,next);ctx.closePath();ctx.fillStyle=colors[i%colors.length];ctx.fill();angle=next;});
    ctx.beginPath();ctx.arc(cx,cy,r*.65,0,2*Math.PI);ctx.fillStyle='#151e2b';ctx.fill();
    ctx.fillStyle='#dce7fa';ctx.textAlign='center';ctx.font='700 15px Segoe UI, Arial';ctx.fillText(films.length+' фильмов',cx,cy+5);
    const startX=Math.max(cx+r+25,w*.49),step=Math.min(27,(h-28)/films.length);
    ctx.textAlign='left';ctx.font='12px Segoe UI, Arial';
    films.forEach((f,i)=>{const yy=20+i*step;ctx.fillStyle=colors[i%colors.length];ctx.fillRect(startX,yy,10,10);ctx.fillStyle='#bdcee3';const name=f.title.length>19?f.title.slice(0,17)+'…':f.title;ctx.fillText(name,startX+17,yy+10);});
  }
  let resizeTimer;
  const redraw=()=>{drawRevenue(window.CINEMA_REVENUE||[]);drawFilms(window.CINEMA_FILMS||[]);};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',redraw);else redraw();
  window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(redraw,120);});
})();
