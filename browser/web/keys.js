'use strict';
// The keyboard at the table. A key only presses what stands on the page: a listed move, the gold button, Moves or a card of
// the player's own. The replay keeps its own keys (watch.js), and Escape is handled where each thing it closes is drawn.
const shortcuts=(()=>{
  // The card the keyboard stands on, kept while the computer's steps draw the table anew. led: the last thing done was done by a key here.
  // clicked: what has the focus because of the mouse (mouse: it was used last). Enter does not mean that button again.
  let held='', led=false, mouse=false, moving=false, clicked=null;
  const list=[['1 to 9','Make the listed move with that number, while the move list or a card is open'],['Enter or Space','Press the gold button'],
    ['E','End your turn'],['Z','Undo a practice move or take back a move in a Bot Match'],['M','Open or close the move list, where it is tucked away'],['Arrow keys','Go from card to card on your side. Enter opens the card with its moves'],
    ['Esc','Close what is open, or leave the card'],['Left, Right and Space','In a replay: one step back, one step on, play or pause']];
  const help=()=>'<dl class="keys">'+list.map(([key,does])=>'<div><dt>'+key.split(/( to | or |, | and )/).map((part,i)=>i%2?part:'<kbd>'+part+'</kbd>').join('')+'</dt><dd>'+does+'.</dd></div>').join('')+'</dl>';
  const table=()=>!!match?.view && !match.replay && (['#table','#duel'].includes(location.hash) || !!match.practice&&location.hash==='#watch');
  const ready=()=>table() && !(busy&&!pondering) && !$('#game').inert;
  const seen=node=>!!node && node.getClientRects().length>0 && !node.closest('[inert]') && !node.disabled;
  const middle=node=>{const r=node.getBoundingClientRect();return r.left+r.width/2;};
  // The player's cards in rows, from the top of the window down, each from left to right. The tray covers what is under it.
  const rows=()=>['.tray .card[data-card]','.fan .card','.side.you .board .card','.hand .card']
    .map(where=>/** @type {HTMLElement[]} */([...document.querySelectorAll('#game '+where)]).filter(seen)).filter(row=>row.length)
    .map(row=>row[0].closest('.board')?row.sort((a,b)=>middle(a)-middle(b)):row);
  // The first nine moves of a list wear their number. The gold button under it has none: Enter and E are its keys.
  function number(root=document){
    /** @type {HTMLElement[]} */([...root.querySelectorAll('aside .moves .move,.inspect .move')]).slice(0,9).forEach((button,i)=>{
      button.dataset.key=String(i+1);
      button.setAttribute('aria-keyshortcuts',String(i+1));
    });
  }
  function go(key){
    const all=rows(), at=all.findIndex(row=>row.includes(/** @type {HTMLElement} */(document.activeElement)));
    if(!all.length)return;
    let next;
    if(at<0){
      const near=[...all].reverse().flat();
      next=near.find(node=>node.classList.contains('legal'))||near[0];
    }else{
      const from=/** @type {HTMLElement} */(document.activeElement), row=all[at];
      if(key==='ArrowLeft' || key==='ArrowRight')next=row[row.indexOf(from)+(key==='ArrowLeft'?-1:1)];
      else next=all[at+(key==='ArrowUp'?-1:1)]?.reduce((a,b)=>Math.abs(middle(b)-middle(from))<Math.abs(middle(a)-middle(from))?b:a);
    }
    next?.focus();
  }
  // Whether the key did something here. Everything else keeps what the browser does with it.
  function act(key,on){
    if(/^[1-9]$/.test(key)){
      const button=/** @type {HTMLElement|null} */((dialog.open?$('#modal .inspect'):$('aside .moves'))?.querySelector('[data-key="'+key+'"]'));
      if(seen(button))button.click();
      return seen(button);
    }
    if(dialog.open)return false;
    // On a button, a link or a card the keyboard went to, Enter and Space press that one.
    const at=on.closest('button,a,summary');
    if((key==='Enter' || key===' ') && (!at || at===clicked && at.closest('#game'))){
      const gold=/** @type {HTMLElement|undefined} */([...document.querySelectorAll('#game button.gold')].find(seen));
      gold?.click();
      return !!gold;
    }
    if(key==='e'){
      const end=match.ask.choices?.find(m=>m.do==='end_turn');
      if(end)press(end.n);
      return !!end;
    }
    if(key==='z'){
      const back=$(match.practice?'#studyUndo':'#takeback');
      if(!seen(back))return false;
      back.click();
      return true;
    }
    if(key==='m' && tucked.on() && $('[data-list=show]')){
      const open=!tucked.open();
      tucked.show(open);
      // M brings it back, so the focus does not stay on Moves, where Enter would.
      if(!open)/** @type {HTMLElement} */(document.activeElement)?.blur();
      return true;
    }
    if(key.startsWith('Arrow') && !on.closest('ol')){
      go(key);
      return true;
    }
    if(key==='Escape' && on.matches('#game .card')){
      /** @type {HTMLElement} */(on).blur();
      held='';
    }
    return false;
  }
  // Something with a field of its own, or a question, has the keyboard to itself.
  const taken=on=>!!on.closest('input,select,textarea,[contenteditable]') ||
    [...document.querySelectorAll('dialog[open]')].some(box=>box!==dialog || box.querySelector('input,select,textarea'));
  document.addEventListener('keydown',e=>{
    const on=/** @type {Element} */(e.target), pressing=e.key==='Enter' || e.key===' ';
    if(!table())return;
    // Escape lets go of what the mouse took, whoever else handles it: Enter then presses what has the focus.
    if(e.key==='Escape')clicked=null;
    if(e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey || taken(on))return;
    if(e.repeat){
      // A browser presses a focused button again and again while Enter is held.
      if(pressing && on.closest('#game,.inspect'))e.preventDefault();
      return;
    }
    if(!ready())return;
    const before=led;
    led=true;
    mouse=moving=false;
    if(e.key==='Tab' || e.key.startsWith('Arrow'))clicked=null;
    if(act(e.key.length===1?e.key.toLowerCase():e.key,on))e.preventDefault();
    else led=before && !pressing && e.key!=='Tab';
  });
  document.addEventListener('pointerdown',e=>{held='';led=false;mouse=true;clicked=/** @type {Element} */(e.target).closest('button');},true);
  document.addEventListener('focusin',e=>{
    const on=/** @type {HTMLElement} */(e.target);
    if(mouse)clicked=on;
    if(!dialog.contains(on))held=!moving && on.matches('#game .card[data-card]:focus-visible')?on.dataset.card:'';
  });
  // The table was drawn anew under the keyboard. The focus goes back to its card, or Enter would press the gold button instead.
  function back(){
    if(!held || !ready() || match.ask.kind==='waiting' || document.querySelector('dialog[open]') || document.activeElement!==document.body || $('.tray') || tucked.open())return;
    rows().flat().find(node=>node.dataset.card===held)?.focus({preventScroll:true});
  }
  new MutationObserver(back).observe($('#game'),{attributes:true,attributeFilter:['inert']});
  dialog.addEventListener('close',back);
  // An answer of the player's own ends the stay on its card, also where the closing dialog hands that card the focus once more.
  function chosen(data){
    if(!['move','new','takeback'].includes(data.op))return;
    held='';
    moving=true;
  }
  function mount(){
    moving=false;
    number();
    back();
  }
  return {help,number,mount,chosen,led:()=>led};
})();
